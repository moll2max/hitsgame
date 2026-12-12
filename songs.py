"""Editable Hitsgame catalog. Run from the repository root."""

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

CATALOG = Path("songs.csv")
CACHE = Path("build/track_cache.json")
FIELDS = ["id", "filename", "artist", "title", "year", "verified", "enabled"]


def library():
    return {
        p.name: p for p in Path("tracks").iterdir()
        if p.suffix.lower() in (".mp3", ".flac") and p.is_file()
    }


def read_catalog():
    with CATALOG.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";", strict=True)
        if reader.fieldnames != FIELDS:
            raise ValueError(f"Expected CSV header: {';'.join(FIELDS)}")
        rows = list(reader)
    for line, row in enumerate(rows, 2):
        if None in row or None in row.values():
            raise ValueError(f"songs.csv row {line}: expected seven fields")
    return rows


def write_catalog(rows):
    # Replace only after a complete write. Excel may have the file locked.
    stream = tempfile.NamedTemporaryFile(
        dir=CATALOG.parent, mode="w", encoding="utf-8-sig", newline="", delete=False
    )
    temp = Path(stream.name)
    try:
        with stream:
            writer = csv.DictWriter(stream, FIELDS, delimiter=";")
            writer.writeheader()
            writer.writerows(rows)
        temp.replace(CATALOG)
    finally:
        temp.unlink(missing_ok=True)


def read_tags(path):
    if path.suffix.lower() == ".flac":
        output = subprocess.check_output(
            ["metaflac", "--export-tags-to=-", path], encoding="utf-8"
        )
        raw = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
    else:
        output = subprocess.check_output(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", path],
            encoding="utf-8",
        )
        raw = json.loads(output).get("format", {}).get("tags", {})
    aliases = {"TPE1": "ARTIST", "TIT2": "TITLE", "TDRC": "DATE", "TDOR": "ORIGINALDATE"}
    return {aliases.get(k.upper(), k.upper()): v for k, v in raw.items()}, raw


def import_song(path):
    tags, _ = read_tags(path)
    year = re.search(r"(?<!\d)\d{4}(?!\d)", tags.get("ORIGINALDATE") or tags.get("DATE", ""))
    return tags.get("ARTIST", ""), tags.get("TITLE", ""), year[0] if year else ""


def sync(files, importer=import_song):
    rows = read_catalog() if CATALOG.exists() else []
    known = {row["filename"] for row in rows}
    if any(not valid_id(row["id"]) for row in rows):
        validate(rows, files)
    last_id = max((int(row["id"]) for row in rows), default=0)
    before = len(rows)
    for name in sorted(files.keys() - known, key=str.casefold):
        values = importer(files[name])
        if values is None:  # Skipped at the interactive prompt.
            continue
        artist, title, year = values
        last_id += 1
        rows.append({
            "id": str(last_id),
            "filename": name,
            "artist": artist,
            "title": title,
            "year": str(year),
            "verified": "No",
            "enabled": "Yes",
        })
    if len(rows) != before or not CATALOG.exists():
        write_catalog(rows)
        print(f"Songs added to {CATALOG}: {len(rows) - before}")
    return rows


def valid_id(value):
    return value.isascii() and value.isdigit() and int(value) > 0


def enabled(row):
    return row["enabled"].strip().lower() == "yes"


def validate(rows, files, *, check_new=True):
    errors = []
    ids, names, songs = {}, {}, {}
    for line, row in enumerate(rows, 2):
        name = row["filename"]
        label = f"Row {line} ({name})"
        if not valid_id(row["id"]):
            errors.append(f"{label}: expected a positive numeric ID")
        elif int(row["id"]) in ids:
            errors.append(f"{label}: duplicate ID from row {ids[int(row['id'])]}")
        else:
            ids[int(row["id"])] = line
        if not name or Path(name).name != name or Path(name).suffix.lower() not in (".flac", ".mp3"):
            errors.append(f"{label}: invalid filename")
        if name in names:
            errors.append(f"{label}: duplicate filename from row {names[name]}")
        names[name] = line
        for field in ("verified", "enabled"):
            if row[field].strip().lower() not in ("yes", "no"):
                errors.append(f"{label}: {field} must be Yes or No")
        issues = []
        if name not in files:
            issues.append("missing audio file")
        for field in ("artist", "title"):
            if not row[field].strip():
                issues.append(f"missing {field}")
        year = row["year"]
        if not re.fullmatch("[0-9]{4}", year) or not 1800 <= int(year) <= date.today().year:
            issues.append(f"invalid year {year!r} (1800–{date.today().year})")
        if issues:
            message = f"{label}: {', '.join(issues)}"
            if enabled(row):
                errors.append(message)
            else:
                print(f"Warning (disabled): {message}", file=sys.stderr)
        key = tuple(row[k].strip().casefold() for k in ("artist", "title"))
        if all(key) and key in songs:
            print(f"Warning: {label}: possible duplicate song of row {songs[key]}", file=sys.stderr)
        songs[key] = line
    if check_new:
        for name in sorted(files.keys() - names.keys()):
            errors.append(f"{name}: missing from catalog, run python songs.py sync")
    if errors:
        raise ValueError("\n".join(errors))


def audio_hash(path, cache):
    key = os.path.normcase(os.path.abspath(path))
    stat = path.stat()
    signature = dict(size=stat.st_size, mtime_ns=stat.st_mtime_ns)
    entry = cache.get(key)
    if (
        isinstance(entry, dict)
        and all(entry.get(k) == v for k, v in signature.items())
        and isinstance(entry.get("md5sum"), str)
        and re.fullmatch("[0-9a-f]{32}", entry["md5sum"])
    ):
        digest = entry["md5sum"]
    elif path.suffix.lower() == ".flac":
        digest = subprocess.check_output(["metaflac", "--show-md5sum", path], text=True).strip()
        if not re.fullmatch("[0-9a-f]{32}", digest) or digest == "0" * 32:
            raise ValueError(f"{path}: missing FLAC MD5 checksum")
    else:
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "md5").hexdigest()
    return dict(signature, md5sum=digest)


def load_tracks(config, track_type, importer=import_song):
    try:
        files = library()
        rows = sync(files, importer)
        validate(rows, files, check_new=False)
        try:
            cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            cache = {}
        if not isinstance(cache, dict):
            cache = {}
        updated = {}
        tracks = []
        for row in rows:
            if not enabled(row):
                continue
            path = files[row["filename"]]
            entry = audio_hash(path, cache)
            updated[os.path.normcase(os.path.abspath(path))] = entry
            digest = entry["md5sum"]
            tracks.append(track_type(
                year=int(row["year"]),
                fname=str(path),
                title=row["title"],
                artist=row["artist"],
                md5sum=digest,
                url=config.url_prefix + digest + ".mp4",
            ))
        if not tracks:
            raise ValueError("No enabled songs to generate.")
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(updated, indent=2, sort_keys=True), encoding="utf-8")
        return sorted(tracks)
    except (OSError, ValueError, csv.Error, subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc)) from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["sync", "validate", "stats"])
    command = parser.parse_args().command
    try:
        files = library()
        rows = sync(files) if command == "sync" else read_catalog()
        validate(rows, files)
        active = [r for r in rows if enabled(r)]
        verified = sum(r["verified"].strip().lower() == "yes" for r in rows)
        print(f"{len(rows)} songs, {len(active)} enabled, {verified} verified.")
        if command == "stats":
            decades = Counter(int(r["year"]) // 10 * 10 for r in active)
            for decade, count in sorted(decades.items()):
                print(f"{decade}s: {count}")
    except (OSError, ValueError, csv.Error, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
