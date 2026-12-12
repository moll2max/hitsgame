import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import songs
from mkhitsgame import Track


class CatalogTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(contextlib.chdir(root))
        Path("tracks").mkdir()
        self.audio = Path("tracks/Kölsch.mp3")
        self.audio.write_bytes(b"fixture")
        self.config = SimpleNamespace(url_prefix="https://example.com/")
        self.rows = songs.sync(songs.library(), lambda _: ("A; B", "Test", "1907"))

    def test_edit_survives_sync_and_cache_loss(self):
        self.assertTrue(songs.CATALOG.read_bytes().startswith(b"\xef\xbb\xbf"))
        first = songs.load_tracks(self.config, Track)[0]
        self.assertEqual(first.artist, "A; B")
        self.assertEqual(first.md5sum, hashlib.md5(b"fixture").hexdigest())
        self.assertNotIn("artist", next(iter(json.loads(songs.CACHE.read_text()).values())))
        songs.CACHE.unlink()
        self.rows[0].update(artist="Höhner", title="Edited", year="1999", verified="Yes")
        songs.write_catalog(self.rows)
        before = songs.CATALOG.read_bytes()
        with patch("songs.read_tags", side_effect=AssertionError):
            second = songs.load_tracks(self.config, Track)[0]
        self.assertEqual(second, first._replace(artist="Höhner", title="Edited", year=1999))
        self.assertEqual(before, songs.CATALOG.read_bytes())
        self.assertEqual(self.audio.read_bytes(), b"fixture")

    def test_sync_adds_only_new_files_and_skips_disabled(self):
        self.rows[0].update(enabled="No", verified="Yes", id="42")
        songs.write_catalog(self.rows)
        Path("tracks/new.FLAC").touch()
        with self.assertRaisesRegex(ValueError, "missing from catalog"):
            songs.validate(self.rows, songs.library())
        with patch("songs.subprocess.check_output", side_effect=[
            "TITLE=New\nARTIST=X\nDATE=2010\nORIGINALDATE=1980-03-01", "a" * 32
        ]):
            tracks = songs.load_tracks(self.config, Track)
        self.assertEqual([(t.title, t.year) for t in tracks], [("New", 1980)])
        old, new = songs.read_catalog()
        self.assertEqual(old, self.rows[0])
        self.assertEqual(new["id"], "43")
        self.assertEqual(new["verified"], "No")

    def test_mp3_tag_aliases_and_missing_year(self):
        raw = {"TPE1": "Artist", "TIT2": "Title", "TDOR": "unknown"}
        with patch("songs.subprocess.check_output", return_value=json.dumps({"format": {"tags": raw}})):
            self.assertEqual(songs.import_song(self.audio), ("Artist", "Title", ""))

    def test_validation_reports_all_errors(self):
        self.rows += [self.rows[0].copy(), dict(self.rows[0], filename="missing.mp3")]
        self.rows[0].update(title="", year="203x", verified="maybe")
        warnings = io.StringIO()
        with contextlib.redirect_stderr(warnings), self.assertRaises(ValueError) as err:
            songs.validate(self.rows, songs.library())
        for issue in ("missing title", "invalid year", "verified", "duplicate ID",
                      "duplicate filename", "missing audio file"):
            self.assertIn(issue, str(err.exception))
        self.assertIn("possible duplicate song", warnings.getvalue())

    def test_wrong_delimiter_does_not_overwrite_catalog(self):
        songs.CATALOG.write_text("id,filename\n1,example.mp3\n", encoding="utf-8")
        original = songs.CATALOG.read_bytes()
        with self.assertRaisesRegex(ValueError, "header"):
            songs.sync(songs.library())
        self.assertEqual(original, songs.CATALOG.read_bytes())


if __name__ == "__main__":
    unittest.main()
