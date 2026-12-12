#!/usr/bin/env python3

# Hitsgame -- Build cards for a music game
# Copyright 2023 Ruud van Asseldonk
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, version 3.
#
# -----------------------------------------------------------------------------
# JECKSTER EDITION
# -----------------------------------------------------------------------------
# This is a drop-in replacement for mkhitsgame.py that renders the cards with
# the Jeckster (Cologne Karneval) look:
#   * Front  = full-bleed carnival-coloured frame (cycles card to card),
#              white inner field, big red YEAR hero, artist above, title below.
#   * Back   = solid Cologne-red frame, white field, centered QR, and the
#              white caption "Scan & loss jonn!" sitting on the red band.
# All of the audio / metadata / encoding logic is UNCHANGED from upstream.
# Only the SVG drawing (constants, Config, render_page_style, render_svg) is new.
# See JECKSTER_NOTES.md for setup + the extra mkhitsgame.toml keys.
# -----------------------------------------------------------------------------

from __future__ import annotations

import html
import os
import os.path
import re
import subprocess
import sys
import tomllib
import hashlib
import shutil
import json

import qrcode  # type: ignore

from typing import Dict, Iterable, List, Literal, NamedTuple, Tuple
from collections import Counter
from qrcode.image.svg import SvgPathImage  # type: ignore

PAGE_WIDTH_MM = 210.0
PAGE_HEIGHT_MM = 297.0
CARD_SIDE_MM = 62.0
CARD_RADIUS_MM = 4.0
CARD_INSET_MM = 2.4
CARD_WIDTH = 3
CARD_HEIGHT = 4
FOOTER_MARGIN_MM = 12.0

# --- Jeckster design tokens --------------------------------------------------
# Visible coloured frame band, from the cut line inward to the white field.
FRAME_INSET_MM = 5.0
# Corner radius of the inner white field (the cards themselves are square-cut).
FIELD_RADIUS_MM = 3.0

# --- Cricut cut-only mode (home duplex print + Cricut cuts) ------------------
# 3x4 = 12 cards/sheet at 53.5mm. Design Space's own Print-Then-Cut flatly
# refuses a 5-row (15-card) layout on A4 regardless of card size -- confirmed
# by testing, not just a margin/fit shortfall -- so 4 rows is the real cap
# for genuine camera-calibrated PTC on A4. 53.5mm/3x4 matches the exact
# layout measured from a real Design Space A4 Print-Then-Cut export (left
# margin 22.3mm, top margin 22.2mm, ~0.5mm card gaps), so our own generated
# card art lines up with marks Design Space has already validated it accepts.
CRICUT_CARD_SIDE_MM = 53.5
CRICUT_COLS = 3
CRICUT_ROWS = 4
CRICUT_GAP_MM = 2.0           # gap between cards (room for the blade + bleed)
CRICUT_BLEED_MM = 1.0         # art extends this far beyond each cut line
CARD_CORNER_MM = 4.0          # rounded-corner radius of the cut line

TRACK_CACHE_PATH = os.path.join("build", "track_cache.json")


def check_tool_availability():
    """
    Check if required tools are available.
    """
    tools = {
        'ffprobe': shutil.which('ffprobe'),
        'ffmpeg': shutil.which('ffmpeg'),
        'metaflac': shutil.which('metaflac')
    }

    missing_tools = [tool for tool, path in tools.items() if path is None]

    if missing_tools:
        print(f"Error: The following required tools are not found in PATH: {', '.join(missing_tools)}")
        print("Please install FFmpeg and FLAC tools and ensure they are in your PATH.")
        print("For Windows:")
        print("  - FFmpeg: Download from https://ffmpeg.org/download.html")
        print("  - FLAC tools: Download from https://xiph.org/flac/download.html")
        print("  - Or install via chocolatey: choco install ffmpeg flac")
        print("  - Or install via winget: winget install FFmpeg.FFmpeg && winget install FLAC.FLAC")
        sys.exit(1)

    return tools


def metaflac_get_tags(fname: str) -> Tuple[str, Dict[str, str], Dict[str, str]]:
    """
    Return the metadata tags (Vorbis comments) from the file. If a tag is
    repeated, only the last value is kept. Returns the audio data md5sum as
    well.

    Returns: (md5sum, normalized_tags, raw_tags)
    """
    try:
        out = subprocess.check_output(
            ["metaflac", "--show-md5sum", "--export-tags-to=-", fname],
            encoding="utf-8",
        )
    except FileNotFoundError:
        print(f"Error: metaflac not found. Please install FLAC tools and ensure they are in your PATH.")
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(f"Error running metaflac on {fname}: {e}")
        sys.exit(1)

    lines = out.splitlines()
    md5sum = lines[0]

    if md5sum == "00000000000000000000000000000000":
        print(f"{fname} has no embedded md5sum, re-encode with -f8")
        sys.exit(1)

    tags = [line.split("=", maxsplit=1) for line in lines[1:]]
    tags = [t for t in tags if len(t) == 2]
    raw_tags = {k: v for k, v in tags}
    normalized_tags = {k.upper(): v for k, v in tags}
    return md5sum, normalized_tags, raw_tags


def ffprobe_get_tags(fname: str) -> Tuple[str, Dict[str, str], Dict[str, str]]:
    """
    Return the metadata tags from MP3 files using ffprobe.
    Since MP3 files don't have embedded MD5 checksums, we calculate one from the file content.

    Returns: (md5sum, normalized_tags, raw_tags)
    """
    try:
        # Get metadata using ffprobe
        out = subprocess.check_output([
            "ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", fname
        ], encoding="utf-8", stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        print(f"Error: ffprobe not found. Please install FFmpeg and ensure it's in your PATH.")
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(f"Error running ffprobe on {fname}: {e}")
        sys.exit(1)

    import json
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        print(f"Error: Invalid JSON output from ffprobe for {fname}")
        sys.exit(1)

    # Extract tags from the format section
    format_tags = data.get("format", {}).get("tags", {})

    # Normalize tag names to uppercase (similar to FLAC Vorbis comments)
    tags = {}
    for key, value in format_tags.items():
        # Handle common MP3 tag variations
        key_upper = key.upper()
        if key_upper in ["ARTIST", "TITLE", "DATE", "ORIGINALDATE"]:
            tags[key_upper] = value
        elif key_upper == "TPE1":  # ID3v2 artist tag
            tags["ARTIST"] = value
        elif key_upper == "TIT2":  # ID3v2 title tag
            tags["TITLE"] = value
        elif key_upper == "TDRC":  # ID3v2 recording date
            tags["DATE"] = value
        elif key_upper == "TDOR":  # ID3v2 original release date
            tags["ORIGINALDATE"] = value

    # Calculate MD5 hash of the file content
    md5_hash = hashlib.md5()
    try:
        with open(fname, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                md5_hash.update(chunk)
        md5sum = md5_hash.hexdigest()
    except IOError as e:
        print(f"Error reading file {fname}: {e}")
        sys.exit(1)

    return md5sum, tags, format_tags


def get_audio_metadata(fname: str) -> Tuple[str, Dict[str, str], Dict[str, str]]:
    """
    Get metadata from audio files. Supports both FLAC and MP3 formats.

    Returns: (md5sum, normalized_tags, raw_tags)
    """
    if fname.lower().endswith('.flac'):
        return metaflac_get_tags(fname)
    elif fname.lower().endswith('.mp3'):
        return ffprobe_get_tags(fname)
    else:
        raise ValueError(f"Unsupported file format: {fname}")


def get_track_cache_key(fname: str) -> str:
    return os.path.normcase(os.path.abspath(fname))


def get_track_cache_signature(fname: str) -> Dict[str, int]:
    stat = os.stat(fname)
    return {
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def load_track_cache() -> Dict[str, Dict[str, object]]:
    try:
        with open(TRACK_CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        pass
    except json.JSONDecodeError:
        pass
    return {}


def save_track_cache(cache: Dict[str, Dict[str, object]]) -> None:
    with open(TRACK_CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, sort_keys=True)


def get_cached_track(
    cache: Dict[str, Dict[str, object]], config: Config, fname: str
) -> Track | None:
    cache_key = get_track_cache_key(fname)
    entry = cache.get(cache_key)
    if not isinstance(entry, dict):
        return None

    signature = get_track_cache_signature(fname)
    if entry.get("size") != signature["size"] or entry.get("mtime_ns") != signature["mtime_ns"]:
        return None

    try:
        md5sum = str(entry["md5sum"])
        return Track(
            int(entry["year"]),
            fname,
            str(entry["title"]),
            str(entry["artist"]),
            md5sum,
            config.url_prefix + md5sum + ".mp4",
        )
    except (KeyError, TypeError, ValueError):
        return None


def update_track_cache(
    cache: Dict[str, Dict[str, object]], track: Track
) -> None:
    signature = get_track_cache_signature(track.fname)
    cache[get_track_cache_key(track.fname)] = {
        "artist": track.artist,
        "md5sum": track.md5sum,
        "mtime_ns": signature["mtime_ns"],
        "size": signature["size"],
        "title": track.title,
        "year": track.year,
    }


class Track(NamedTuple):
    year: int
    fname: str
    title: str
    artist: str
    md5sum: str
    url: str

    @staticmethod
    def load(config: Config, fname: str, cache: Dict[str, Dict[str, object]] | None = None) -> Track:
        """
        Create a track from an input filename. Supports both FLAC and MP3.
        """
        if cache is not None:
            cached_track = get_cached_track(cache, config, fname)
            if cached_track is not None:
                return cached_track

        md5sum, tags, raw_tags = get_audio_metadata(fname)

        title = tags.get("TITLE")
        artist = tags.get("ARTIST")
        date = tags.get("ORIGINALDATE", tags.get("DATE"))

        def show_available_tags_and_exit(missing_tag: str):
            print(f"\n{fname}: No {missing_tag} tag present.")
            print("Available tags in this file:")
            if raw_tags:
                for key, value in raw_tags.items():
                    # Truncate very long values for display
                    display_value = value if len(value) <= 50 else value[:47] + "..."
                    print(f"  {key}: {display_value}")
                print("\nPlease add or fix the metadata tags in your audio file.")
                print("Common tag mappings:")
                print("  For ARTIST: use 'ARTIST' or 'TPE1' (for MP3)")
                print("  For TITLE: use 'TITLE' or 'TIT2' (for MP3)")
                print("  For DATE: use 'DATE', 'ORIGINALDATE', 'TDRC', or 'TDOR' (for MP3)")
            else:
                print("  No metadata tags found in this file.")
            sys.exit(1)

        if title is None:
            show_available_tags_and_exit("TITLE")
        if artist is None:
            show_available_tags_and_exit("ARTIST")
        if date is None:
            show_available_tags_and_exit("ORIGINALDATE or DATE")

        url = config.url_prefix + md5sum + ".mp4"
        year = int(date[0:4])
        track = Track(year, fname, title, artist, md5sum, url)

        if cache is not None:
            update_track_cache(cache, track)

        return track

    def out_fname(self) -> str:
        return self.md5sum + ".mp4"

    def encode_to_out(self) -> None:
        """
        Encode the input audio file (FLAC or MP3) to an mp4 file in the output directory,
        under an unpredictable (but reproducible) name based on the audio
        md5sum. The resulting file has all metadata removed on purpose.
        """
        out_fname = os.path.join("out", self.out_fname())
        if os.path.isfile(out_fname):
            return

        # fmt:off
        subprocess.check_call([
            "ffmpeg",
            "-i", self.fname,
            # Copy the audio stream, and no other stream (no cover art).
            "-map", "0:a",
            # By default ffmpeg copies metadata from the input file (file 0).
            # Disable this by copying from the non-existing file -1 instead.
            "-map_metadata", "-1",
            # Really disable metadata writing, including the encoder tag.
            "-write_xing", "0",
            "-id3v2_version", "0",
            # Downmix stereo to mono (audio channels = 1). When we play the
            # game we listen on a phone speaker or bluetooth speaker anyway.
            "-ac", "1",
            # Encode as AAC at 192kbps.
            "-b:a", "192k",
            "-c:a", "aac",
            out_fname,
        ])
        # fmt:on

    def qr_svg(self) -> Tuple[str, int]:
        """
        Render a QR code for the URL as SVG path, return also the side length
        (in SVG units, which by convention we map to mm).
        """
        from qrcode.compat.etree import ET  # type: ignore

        # A box size of 10 means that every "pixel" in the code is 1mm, but we
        # don't know how many pixels wide and tall the code is, so return that
        # too, the "pixel size". Note, it is independent of the specified box
        # size, we always have to divide by 10.
        qr = qrcode.make(self.url, image_factory=SvgPathImage, box_size=8)
        return ET.tostring(qr.path).decode("ascii"), qr.pixel_size / 10


class Config(NamedTuple):
    url_prefix: str
    font: str

    # Whether to include a grid in the output. This is good for inspecting the
    # output on a computer, but for print, unless you want to use the grid as
    # a guide for scissors to cut, you probably want to enable crop marks and
    # disable the grid, so a slight misalignment when cutting does not result
    # in a line near the edge of the card.
    grid: bool

    # Whether to include crop marks in the output that indicate where to cut.
    crop_marks: bool

    # --- Jeckster appearance (all optional, sensible defaults) ---------------
    # Heavy display face for the YEAR hero + back caption. Oswald looks best.
    display_font: str = "Oswald"
    # Cologne red used for the back frame, the year and the caption.
    brand_color: str = "#cf1f2e"
    # Inner field colour.
    paper_color: str = "#ffffff"
    # Body text colour (artist + title).
    ink_color: str = "#1b1b1f"
    # Carnival palette cycled across the FRONT frames, card to card.
    accent_palette: Tuple[str, ...] = (
        "#f0a92e",  # gold
        "#2c8f86",  # teal
        "#d23f93",  # magenta
        "#6b3fa0",  # purple
        "#ec6a3a",  # coral
    )
    # Caption printed on the red QR side.
    qr_caption: str = "Scan & loss jonn!"
    # Page colour behind the 3x4 block of cards (only shows in the margins).
    page_background: str = "#ffffff"
    # Sprinkle a few confetti dots on the coloured frame band.
    confetti: bool = True
    # Cricut Print-then-Cut layout (rounded 2x3 sheets + cut layer) instead of
    # the full A4 paper-cutter sheet.
    cricut: bool = False
    # Stroke colour used for the cut lines (so they're easy to spot / set as
    # "Cut" in Design Space). Any non-print hairline colour is fine.
    cut_color: str = "#1f6fff"

    # Horizontal correction for a printer/tray registration bias, applied only
    # to the printed artwork+alignment marks (never to the Cricut cut file,
    # which is positioned in Design Space and never passes through the
    # printer). Positive shifts content right, negative shifts it left.
    # Calibrate by printing a sheet and measuring the left vs. right margin.
    print_offset_x_mm: float = 0.0

    @staticmethod
    def load(fname: str) -> Config:
        with open(fname, "rb") as f:
            toml = tomllib.load(f)
        palette = toml.get("accent_palette")
        return Config(
            url_prefix=toml["url_prefix"],
            font=toml.get("font", "Oswald"),
            grid=toml["grid"],
            crop_marks=toml["crop_marks"],
            display_font=toml.get("display_font", "Oswald"),
            brand_color=toml.get("brand_color", "#cf1f2e"),
            paper_color=toml.get("paper_color", "#ffffff"),
            ink_color=toml.get("ink_color", "#1b1b1f"),
            accent_palette=tuple(palette) if palette else (
                "#f0a92e", "#2c8f86", "#d23f93", "#6b3fa0", "#ec6a3a",
            ),
            qr_caption=toml.get("qr_caption", "Scan & loss jonn!"),
            page_background=toml.get("page_background", "#ffffff"),
            confetti=toml.get("confetti", True),
            cricut=toml.get("cricut", False),
            cut_color=toml.get("cut_color", "#1f6fff"),
            print_offset_x_mm=toml.get("print_offset_x_mm", 0.0),
        )


def _join_tokens(tokens: List[str]) -> str:
    """Join tokens with a space, except directly after a / (no space needed)."""
    if not tokens:
        return ""
    result = tokens[0]
    for t in tokens[1:]:
        result += t if result.endswith("/") else (" " + t)
    return result


def line_break_text(s: str, max_chars_per_line: int = 20) -> List[str]:
    """
    Greedily wrap text into at most 3 lines of at most max_chars_per_line
    characters. Breaks at spaces, after / (slash stays on the preceding line),
    after , (comma stays on the preceding line), and around & (treated as a
    standalone word). Surplus words beyond 3 lines are folded onto the 3rd.
    """
    # Normalise: space after bare comma, spaces around bare ampersand.
    normalized = re.sub(r",(?!\s)", ", ", s)
    normalized = re.sub(r"\s*&\s*", " & ", normalized).strip()

    # Tokenize: split on whitespace, then sub-split after each / within chunks.
    raw_tokens: List[str] = []
    for chunk in re.split(r"\s+", normalized):
        if not chunk:
            continue
        parts = re.split(r"(?<=/)", chunk)
        raw_tokens.extend(p for p in parts if p)

    if not raw_tokens:
        return [s]

    # Fast path: rejoined form fits on one line.
    joined = _join_tokens(raw_tokens)
    if len(joined) <= max_chars_per_line:
        return [joined]

    lines: List[str] = []
    current: List[str] = []
    current_len = 0

    for token in raw_tokens:
        sep = 0 if (current and current[-1].endswith("/")) else (1 if current else 0)

        if not current:
            current.append(token)
            current_len = len(token)
        elif current_len + sep + len(token) <= max_chars_per_line:
            current.append(token)
            current_len += sep + len(token)
        elif len(lines) < 2:
            lines.append(_join_tokens(current))
            current = [token]
            current_len = len(token)
        else:
            # Cap at 3 lines: fold remaining tokens onto the third line.
            current.append(token)
            current_len += sep + len(token)

    if current:
        lines.append(_join_tokens(current))

    return lines


# Glyph advance widths (as a fraction of font-size) for Oswald SemiBold and
# Regular, sampled directly from the font for codepoints 0x20-0xFF (Basic
# Latin + Latin-1 Supplement, which covers umlauts/accents in band names like
# "BLOM UN BLUEMCHER"). Indexed by (codepoint - 0x20); codepoints outside this
# range fall back to the widest measured ratio as a safe upper bound.
# A flat per-character guess (e.g. "assume every char is ~0.5 * font-size")
# is either too loose -- letting genuinely too-wide lines render uncompressed
# past the card's white field -- or, if tuned conservative enough to never
# miss those, too tight, needlessly compressing most lines that actually fit
# fine. Real per-glyph widths avoid both failure modes.
OSWALD_SEMIBOLD_CHAR_WIDTH = [
    0.25, 0.247, 0.34, 0.524, 0.486, 0.982, 0.578, 0.161, 0.329, 0.314, 0.418, 0.442, 0.227, 0.32, 0.232, 0.411,
    0.543, 0.384, 0.506, 0.506, 0.515, 0.502, 0.531, 0.428, 0.516, 0.53, 0.261, 0.27, 0.393, 0.436, 0.393, 0.483,
    0.94, 0.538, 0.574, 0.553, 0.573, 0.438, 0.425, 0.572, 0.6, 0.29, 0.339, 0.552, 0.433, 0.695, 0.554, 0.576,
    0.552, 0.576, 0.583, 0.505, 0.438, 0.578, 0.522, 0.704, 0.508, 0.49, 0.43, 0.334, 0.411, 0.321, 0.469, 0.363,
    0.301, 0.449, 0.493, 0.456, 0.49, 0.46, 0.313, 0.489, 0.495, 0.257, 0.261, 0.493, 0.264, 0.737, 0.493, 0.471,
    0.492, 0.491, 0.37, 0.413, 0.342, 0.49, 0.413, 0.595, 0.431, 0.436, 0.382, 0.358, 0.257, 0.367, 0.474, 0.982,
    0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982,
    0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982, 0.982,
    0.25, 0.231, 0.442, 0.47, 0.554, 0.471, 0.216, 0.463, 0.42, 0.879, 0.426, 0.481, 0.475, 0.982, 0.89, 0.35,
    0.521, 0.442, 0.463, 0.464, 0.301, 0.48, 0.515, 0.215, 0.353, 0.368, 0.429, 0.491, 0.872, 0.906, 0.912, 0.482,
    0.538, 0.538, 0.538, 0.538, 0.538, 0.538, 0.692, 0.553, 0.438, 0.438, 0.438, 0.438, 0.29, 0.29, 0.29, 0.29,
    0.553, 0.554, 0.576, 0.576, 0.576, 0.576, 0.576, 0.464, 0.565, 0.578, 0.578, 0.578, 0.578, 0.49, 0.549, 0.536,
    0.449, 0.449, 0.449, 0.449, 0.449, 0.449, 0.672, 0.456, 0.46, 0.46, 0.46, 0.46, 0.268, 0.268, 0.268, 0.268,
    0.51, 0.493, 0.471, 0.471, 0.471, 0.471, 0.471, 0.433, 0.466, 0.49, 0.49, 0.49, 0.49, 0.436, 0.484, 0.436,
]
OSWALD_REGULAR_CHAR_WIDTH = [
    0.229, 0.208, 0.266, 0.486, 0.491, 0.891, 0.606, 0.127, 0.298, 0.26, 0.398, 0.415, 0.187, 0.303, 0.188, 0.369,
    0.517, 0.378, 0.478, 0.477, 0.483, 0.476, 0.503, 0.386, 0.499, 0.502, 0.197, 0.215, 0.373, 0.415, 0.373, 0.483,
    0.904, 0.492, 0.524, 0.515, 0.527, 0.407, 0.391, 0.535, 0.561, 0.248, 0.301, 0.495, 0.397, 0.66, 0.528, 0.539,
    0.48, 0.541, 0.519, 0.473, 0.413, 0.543, 0.505, 0.729, 0.482, 0.481, 0.417, 0.34, 0.369, 0.31, 0.443, 0.344,
    0.278, 0.409, 0.447, 0.411, 0.442, 0.421, 0.287, 0.441, 0.445, 0.229, 0.23, 0.429, 0.229, 0.68, 0.439, 0.425,
    0.446, 0.443, 0.321, 0.374, 0.308, 0.44, 0.385, 0.588, 0.389, 0.392, 0.347, 0.3, 0.239, 0.321, 0.447, 0.945,
    0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945,
    0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945, 0.945,
    0.229, 0.208, 0.388, 0.398, 0.55, 0.457, 0.212, 0.427, 0.4, 0.862, 0.373, 0.455, 0.387, 0.945, 0.888, 0.284,
    0.453, 0.415, 0.422, 0.426, 0.277, 0.441, 0.492, 0.176, 0.352, 0.34, 0.419, 0.481, 0.945, 0.945, 0.874, 0.48,
    0.492, 0.492, 0.492, 0.492, 0.492, 0.492, 0.635, 0.515, 0.407, 0.407, 0.407, 0.407, 0.248, 0.248, 0.248, 0.248,
    0.518, 0.528, 0.539, 0.539, 0.539, 0.539, 0.539, 0.383, 0.54, 0.543, 0.543, 0.543, 0.543, 0.481, 0.503, 0.515,
    0.409, 0.409, 0.409, 0.409, 0.409, 0.409, 0.651, 0.411, 0.421, 0.421, 0.421, 0.421, 0.224, 0.224, 0.224, 0.224,
    0.471, 0.439, 0.425, 0.425, 0.425, 0.425, 0.425, 0.346, 0.424, 0.44, 0.44, 0.44, 0.44, 0.392, 0.447, 0.392,
]


def estimate_text_width_mm(
    s: str, char_width_ratios: List[float], font_size_mm: float, letter_spacing_mm: float = 0.0
) -> float:
    """Estimate rendered width using per-glyph advance ratios (see above)."""
    if not s:
        return 0.0
    fallback = max(char_width_ratios)
    total = 0.0
    for ch in s:
        idx = ord(ch) - 0x20
        ratio = char_width_ratios[idx] if 0 <= idx < len(char_width_ratios) else fallback
        total += ratio
    width_mm = total * font_size_mm
    if len(s) > 1:
        width_mm += letter_spacing_mm * (len(s) - 1)
    return width_mm


def render_line_tspans(
    x_mm: float,
    y_mm: float,
    line: str,
    class_: str,
    char_width_ratios: List[float],
    font_size_mm: float,
    letter_spacing_mm: float,
    max_width_mm: float | None,
) -> str:
    """
    Render one line as a single <text> with manually positioned <tspan>
    children (explicit x per glyph, computed from real per-glyph advance
    ratios) instead of a plain text run rsvg-convert lays out itself.

    This works around a real bug in this rsvg-convert/Pango build: text runs
    with several distinct glyphs sometimes get a spurious extra gap inserted
    at a seemingly non-deterministic position (reproduces independent of
    font, weight, and even with kerning disabled -- e.g. "OSTERMANN" alone
    renders as "OSTER MANN"). The same investigation also found that
    textLength/lengthAdjust -- which line-fitting previously relied on to
    compress overflowing lines -- is completely inert on this build (tested:
    textLength had zero effect on rendered width). Positioning glyphs
    ourselves sidesteps both bugs at once: Pango only ever shapes one glyph
    per tspan (nothing for the gap bug to trigger on), and compression is
    just arithmetic we control directly.
    """
    total_w = estimate_text_width_mm(line, char_width_ratios, font_size_mm, letter_spacing_mm)
    scale = min(1.0, max_width_mm / total_w) if (max_width_mm is not None and total_w > 0) else 1.0
    eff_font_size = font_size_mm * scale
    eff_letter_spacing = letter_spacing_mm * scale
    fallback = max(char_width_ratios)

    cursor = x_mm - total_w * scale / 2
    tspans = []
    for ch in line:
        idx = ord(ch) - 0x20
        ratio = char_width_ratios[idx] if 0 <= idx < len(char_width_ratios) else fallback
        tspans.append(f'<tspan x="{cursor:.3f}" y="{y_mm:.3f}">{html.escape(ch)}</tspan>')
        cursor += ratio * eff_font_size + eff_letter_spacing

    # Inline style, not a presentation attribute: the CSS class rule (e.g.
    # .artist { font-size: 4.9px }) would otherwise win the cascade and
    # silently ignore any compression scale. letter-spacing:0 guards against
    # it applying on top of the letter_spacing_mm already baked into cursor
    # advancement above, though per-tspan explicit x should already leave
    # nothing for it to add.
    # "px" here matches the rest of this codebase's convention, not literal
    # CSS pixels: the SVG viewBox maps 1 user unit to 1mm, and "mm" as an
    # explicit CSS unit gets run through the standard 96dpi conversion
    # instead of staying 1:1 with user units, inflating the rendered size.
    style = f"font-size:{eff_font_size:.3f}px;letter-spacing:0"
    return f'<text class="{class_}" style="{style}">{"".join(tspans)}</text>'


def render_text_svg(
    x_mm: float,
    y_mm: float,
    s: str,
    class_: str,
    line_height_mm: float = 5.4,
    max_width_mm: float | None = None,
    max_chars_per_line: int = 20,
    char_width_ratios: List[float] | None = None,
    font_size_mm: float = 5.0,
    letter_spacing_mm: float = 0.0,
    line3_shift_mm: float = 0.0,
    line3_line_height_mm: float | None = None,
    line3_font_scale: float = 1.0,
) -> Iterable[str]:
    """
    Render text broken across lines, vertically centred around y_mm.
    max_chars_per_line controls where lines are broken. Two scaling modes:
      - Per-line: when char_width_ratios is given, each line is positioned
        glyph-by-glyph (see render_line_tspans) and compressed to
        max_width_mm if it would otherwise overflow. Without
        char_width_ratios, falls back to a plain <text> run (no compression
        available, since that relies on the same per-glyph width data).
      - Whole-block SVG scale: when overflow was folded onto line 3 (meaning the
        content would need 4+ lines); the entire block is scaled down uniformly
        around (x_mm, y_mm) so it fits in 3 lines without horizontal overflow.

    line3_shift_mm/line3_line_height_mm/line3_font_scale: a plain 3rd line
    (each line still under max_chars_per_line, so block_scale above doesn't
    trigger) is a third case on its own -- the block is simply taller than a
    1-2 line block, but y_mm is a fixed anchor a caller chose assuming ~2
    lines, so a 3rd line grows into whatever sits below (e.g. the artist
    block growing into the year digits). When these are given and the text
    actually wraps to 3 lines: y_mm shifts up by line3_shift_mm,
    line3_line_height_mm replaces line_height_mm, and font_size_mm is
    multiplied by line3_font_scale (shrinking the glyphs themselves --
    tighter line spacing alone still leaves full-size glyphs overlapping).
    All three only apply at that line count -- callers with nothing below
    the block (e.g. title) can leave these at their defaults.
    """
    lines = line_break_text(s, max_chars_per_line)

    if len(lines) == 3:
        y_mm -= line3_shift_mm
        if line3_line_height_mm is not None:
            line_height_mm = line3_line_height_mm
        font_size_mm *= line3_font_scale
        letter_spacing_mm *= line3_font_scale

    # Detect overflow folded onto line 3 and compute a uniform block scale.
    block_scale = 1.0
    if len(lines) == 3 and len(lines[2]) > max_chars_per_line:
        virtual_lines = 2 + (len(lines[2]) + max_chars_per_line - 1) // max_chars_per_line
        block_scale = 3.0 / virtual_lines

    h_mm = line_height_mm * len(lines)

    if block_scale < 1.0:
        yield (
            f'<g transform="translate({x_mm:.3f} {y_mm:.3f})'
            f' scale({block_scale:.4f})'
            f' translate({-x_mm:.3f} {-y_mm:.3f})">'
        )

    line_max_width_mm = max_width_mm if block_scale == 1.0 else None
    for i, line in enumerate(lines):
        dy_mm = line_height_mm * (1 + i) - h_mm / 2 - line_height_mm * 0.28
        if char_width_ratios is not None:
            yield render_line_tspans(
                x_mm, y_mm + dy_mm, line, class_, char_width_ratios, font_size_mm, letter_spacing_mm,
                line_max_width_mm,
            )
        else:
            yield (
                f'<text x="{x_mm}" y="{y_mm + dy_mm}" text-anchor="middle"'
                f' class="{class_}">{html.escape(line)}</text>'
            )

    if block_scale < 1.0:
        yield "</g>"


def page_svg_prefix() -> str:
    return (
        f'<svg version="1.1" width="{PAGE_WIDTH_MM}mm" height="{PAGE_HEIGHT_MM}mm" '
        f'viewBox="0 0 {PAGE_WIDTH_MM} {PAGE_HEIGHT_MM}" '
        'xmlns="http://www.w3.org/2000/svg">'
    )


def render_page_style(config: Config) -> str:
    return f"""
    <style>
      text {{ fill: {config.ink_color}; }}
      .cut-line {{ stroke: #2f3e46; stroke-width: 0.25; }}
      .grid-line {{ stroke: #2f3e46; stroke-width: 0.25; }}
      .year {{ font-family: {config.display_font}; font-size: 18px; font-weight: 700; fill: {config.brand_color}; }}
      .artist {{ font-family: {config.display_font}; font-size: 4.9px; font-weight: 600; letter-spacing: 0.4px; fill: {config.ink_color}; }}
      .title {{ font-family: {config.display_font}; font-size: 5.0px; font-weight: 400; fill: {config.ink_color}; }}
      .caption {{ font-family: {config.display_font}; font-size: 3.0px; font-weight: 600; letter-spacing: 0.35px; fill: #ffffff; }}
      .footer {{ font-family: {config.display_font}; font-size: 4.0px; font-weight: 600; letter-spacing: 0.8px; fill: #ffffff; }}
    </style>
    """


def render_page_background(parts: List[str], config: Config) -> None:
    parts.append(
        f'<rect x="0" y="0" width="{PAGE_WIDTH_MM}" height="{PAGE_HEIGHT_MM}" fill="{config.page_background}" />'
    )


def _rng(seed: int):
    """Tiny deterministic LCG so confetti is reproducible per card."""
    state = (seed * 2654435761 + 1) & 0xFFFFFFFF or 1

    def nxt() -> float:
        nonlocal state
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        return state / 0x7FFFFFFF

    return nxt


def render_confetti(
    parts: List[str], x_mm: float, y_mm: float, side_mm: float, seed: int, colors: Tuple[str, ...]
) -> None:
    """
    Scatter a handful of small dots on the coloured frame band only (i.e. the
    cell minus the inner white field), so they never collide with text or QR.
    """
    rnd = _rng(seed)
    inset = FRAME_INSET_MM
    fx0, fy0 = x_mm + inset, y_mm + inset
    fx1, fy1 = x_mm + side_mm - inset, y_mm + side_mm - inset
    placed, attempts = 0, 0
    while placed < 11 and attempts < 80:
        attempts += 1
        px = x_mm + 1.2 + rnd() * (side_mm - 2.4)
        py = y_mm + 1.2 + rnd() * (side_mm - 2.4)
        # Reject anything inside the white field.
        if fx0 + 0.4 < px < fx1 - 0.4 and fy0 + 0.4 < py < fy1 - 0.4:
            continue
        r = 0.32 + rnd() * 0.5
        col = colors[int(rnd() * len(colors)) % len(colors)]
        parts.append(
            f'<circle cx="{px:.2f}" cy="{py:.2f}" r="{r:.2f}" fill="{col}" opacity="0.85" />'
        )
        placed += 1


def render_card_frame(parts: List[str], x_mm: float, y_mm: float, side_mm: float, frame_color: str, config: Config) -> None:
    """
    Draw one card: a full-bleed coloured frame (square, meets the cut line) and
    a rounded white inner field.
    """
    parts.append(
        f'<rect x="{x_mm}" y="{y_mm}" width="{side_mm}" height="{side_mm}" fill="{frame_color}" />'
    )
    fi = FRAME_INSET_MM
    parts.append(
        f'<rect x="{x_mm + fi}" y="{y_mm + fi}" '
        f'width="{side_mm - 2 * fi}" height="{side_mm - 2 * fi}" '
        f'rx="{FIELD_RADIUS_MM}" ry="{FIELD_RADIUS_MM}" fill="{config.paper_color}" />'
    )


def build_pdf_command(pdf_inputs: List[str]) -> List[str]:
    # rsvg-convert defaults to 90 DPI and bakes physical (mm) sizes into
    # pixel counts at that DPI, then writes those pixel counts straight into
    # the PDF as points (1px -> 1pt). That inflates every page by 90/72x
    # versus its intended physical size (e.g. A4 becomes ~262x371mm instead
    # of 210x297mm). Forcing 72 DPI makes px and pt coincide, so the PDF
    # page matches the SVG's real-world mm dimensions.
    return [
        "rsvg-convert",
        "--format=pdf",
        "--dpi-x=72",
        "--dpi-y=72",
        "--output=build/cards.pdf",
        *pdf_inputs,
    ]


class Table(NamedTuple):
    """
    A table of cards laid out on two-sided paper.
    """
    cells: List[Track]

    # Hitster cards are 65mm wide, so on a 210mm wide A4 paper, we can fit
    # 3 columns and still have 7mm margin on both sides. That may be a bit
    # tight but either way, let's do 3 columns.
    width: int = CARD_WIDTH
    # In the 297mm A4 paper, if we put 4 rows of 65mm that leaves 37mm of
    # margin, about 20mm top and bottom.
    height: int = CARD_HEIGHT

    @staticmethod
    def new() -> Table:
        return Table(cells=[])

    def append(self, track: Track) -> None:
        self.cells.append(track)

    def is_empty(self) -> bool:
        return len(self.cells) == 0

    def is_full(self) -> bool:
        return len(self.cells) >= self.width * self.height

    def render_svg(
        self,
        config: Config,
        mode: Literal["qr"] | Literal["title"],
        page_footer: str,
        card_offset: int = 0,
    ) -> str:
        """
        Render one side of the page as svg. The units are in millimeters.
        `card_offset` is the global index of the first card on this page, used
        to keep the front frame colours cycling continuously across pages.
        """
        side_mm = CARD_SIDE_MM
        tw_mm = side_mm * self.width
        th_mm = side_mm * self.height
        hmargin_mm = (PAGE_WIDTH_MM - tw_mm) / 2
        available_height_mm = PAGE_HEIGHT_MM - FOOTER_MARGIN_MM
        vmargin_mm = (available_height_mm - th_mm) / 2

        parts: List[str] = []
        parts.append(page_svg_prefix())
        parts.append(render_page_style(config))
        render_page_background(parts, config)

        # --- 1. Draw the cards first (opaque frames) -------------------------
        for i, track in enumerate(self.cells):
            if mode == "qr":
                # Mirror over the x-axis so the QR codes line up behind the
                # titles when printed double-sided (flip on the long edge).
                ix = self.width - 1 - (i % self.width)
                iy = i // self.width
                cell_x_mm = hmargin_mm + ix * side_mm
                cell_y_mm = vmargin_mm + iy * side_mm

                render_card_frame(parts, cell_x_mm, cell_y_mm, side_mm, config.brand_color, config)
                if config.confetti:
                    render_confetti(parts, cell_x_mm, cell_y_mm, side_mm, i + 97, ("#ffffff", "#ffd23f"))

                # Caption on the red band, just above the white field.
                parts.append(
                    f'<text x="{cell_x_mm + side_mm / 2}" y="{cell_y_mm + 4.0}" '
                    f'text-anchor="middle" class="caption">{html.escape(config.qr_caption.upper())}</text>'
                )

                # Center the QR on the white field (not resized; if URLs get
                # longer the code simply grows, still well within the field).
                qr_path, qr_mm = track.qr_svg()
                x_mm = cell_x_mm + (side_mm - qr_mm) / 2
                y_mm = cell_y_mm + (side_mm - qr_mm) / 2 + 1.0  # nudge down for the caption
                parts.append(f'<g transform="translate({x_mm}, {y_mm})">')
                parts.append(qr_path)
                parts.append("</g>")

            if mode == "title":
                ix = i % self.width
                iy = i // self.width
                cell_x_mm = hmargin_mm + ix * side_mm
                cell_y_mm = vmargin_mm + iy * side_mm

                frame_color = config.accent_palette[(card_offset + i) % len(config.accent_palette)]
                render_card_frame(parts, cell_x_mm, cell_y_mm, side_mm, frame_color, config)
                if config.confetti:
                    render_confetti(parts, cell_x_mm, cell_y_mm, side_mm, card_offset + i + 13, ("#ffffff", "#ffffff", "#ffd23f"))

                cx_mm = cell_x_mm + 0.5 * side_mm
                cy_mm = cell_y_mm + 0.5 * side_mm
                text_w = side_mm - 2 * FRAME_INSET_MM - 4.0  # usable text width

                # Artist (uppercase) above, year hero centered, title below.
                for part in render_text_svg(
                    cx_mm, cy_mm - 13.0, track.artist.upper(), "artist", max_width_mm=text_w, max_chars_per_line=16,
                    char_width_ratios=OSWALD_SEMIBOLD_CHAR_WIDTH, font_size_mm=4.9, letter_spacing_mm=0.4,
                    # Scaled from the Cricut layout's tuned 6.0/3.8/0.75 by this
                    # card's larger side_mm (62 vs 53.5mm); untested visually
                    # since this non-Cricut path isn't in active use.
                    line3_shift_mm=4.0 * side_mm / CRICUT_CARD_SIDE_MM,
                    line3_line_height_mm=3.8 * side_mm / CRICUT_CARD_SIDE_MM, line3_font_scale=0.75,
                ):
                    parts.append(part)
                parts.append(
                    f'<text x="{cx_mm}" y="{cy_mm + 6.4}" text-anchor="middle" '
                    f'class="year">{track.year}</text>'
                )
                for part in render_text_svg(
                    cx_mm, cy_mm + 17.0, track.title, "title", max_width_mm=text_w,
                    char_width_ratios=OSWALD_REGULAR_CHAR_WIDTH, font_size_mm=5.0,
                ):
                    parts.append(part)

        # --- 2. Draw grid + crop marks ON TOP so they stay visible -----------
        if config.grid:
            parts.append(
                f'<rect x="{hmargin_mm}" y="{vmargin_mm}" '
                f'width="{tw_mm}" height="{th_mm}" '
                'fill="transparent" class="grid-line" stroke-linejoin="miter"/>'
            )
        for ix in range(0, self.width + 1):
            x_mm = hmargin_mm + ix * side_mm
            if config.grid and ix > 0 and ix < self.width:
                parts.append(
                    f'<line x1="{x_mm}" y1="{vmargin_mm}" '
                    f'x2="{x_mm}" y2="{vmargin_mm + th_mm}" class="grid-line" />'
                )
            if config.crop_marks:
                parts.append(
                    f'<line x1="{x_mm}" y1="{vmargin_mm - 5}" x2="{x_mm}" y2="{vmargin_mm - 1}" class="cut-line" />'
                    f'<line x1="{x_mm}" y1="{vmargin_mm + th_mm + 1}" x2="{x_mm}" y2="{vmargin_mm + th_mm + 5}" class="cut-line" />'
                )

        for iy in range(0, self.height + 1):
            y_mm = vmargin_mm + iy * side_mm
            if config.grid and iy > 0 and iy < self.height:
                parts.append(
                    f'<line x1="{hmargin_mm}" y1="{y_mm}" '
                    f'x2="{hmargin_mm + tw_mm}" y2="{y_mm}" class="grid-line" />'
                )
            if config.crop_marks:
                parts.append(
                    f'<line x1="{hmargin_mm - 5}" y1="{y_mm}" x2="{hmargin_mm - 1}" y2="{y_mm}" class="cut-line" />'
                    f'<line x1="{hmargin_mm + tw_mm + 1}" y1="{y_mm}" x2="{hmargin_mm + tw_mm + 5}" y2="{y_mm}" class="cut-line" />'
                )

        # --- 3. Footer (dark so it reads on the white margin) ----------------
        parts.append(
            f'<text x="{PAGE_WIDTH_MM - hmargin_mm}" y="{PAGE_HEIGHT_MM - 6.5}" text-anchor="end" '
            f'class="footer" style="fill:{config.brand_color}">JECKSTER · ALAAF · {html.escape(page_footer)}</text>'
        )

        parts.append("</svg>")
        return "\n".join(parts)

    def render_cricut_svg(
        self,
        config: Config,
        mode: Literal["qr"] | Literal["title"],
        card_offset: int = 0,
    ) -> Tuple[str, str]:
        """
        Returns (print_svg, cut_svg).
        print_svg: artwork + faint corner alignment marks, for home duplex printing.
        cut_svg:   solid cut shapes + same alignment marks (no artwork), for Cricut
                   Design Space. Both share an identical A4 viewBox so positions
                   correspond 1-to-1 when the sheet is placed at mat origin (0,0).
        cut_svg is empty string for qr/back mode.
        """
        cols, rows = CRICUT_COLS, CRICUT_ROWS
        side = CRICUT_CARD_SIDE_MM
        bleed = CRICUT_BLEED_MM
        gap = CRICUT_GAP_MM
        corner = CARD_CORNER_MM
        fi = FRAME_INSET_MM

        block_w = cols * side + (cols - 1) * gap
        block_h = rows * side + (rows - 1) * gap
        hmargin = (PAGE_WIDTH_MM - block_w) / 2
        vmargin = (PAGE_HEIGHT_MM - block_h) / 2

        art: List[str] = []
        cut: List[str] = []

        for i, track in enumerate(self.cells):
            col = i % cols
            row = i // cols
            if mode == "qr":
                col = (cols - 1) - col  # mirror for duplex (flip long edge)
            x = hmargin + col * (side + gap)
            y = vmargin + row * (side + gap)
            cx = x + side / 2
            cy = y + side / 2

            if mode == "title":
                frame_color = config.accent_palette[(card_offset + i) % len(config.accent_palette)]
            else:
                frame_color = config.brand_color

            # Bleed frame: rounded, extends `bleed` beyond the cut on every side.
            art.append(
                f'<rect x="{x - bleed:.2f}" y="{y - bleed:.2f}" '
                f'width="{side + 2 * bleed:.2f}" height="{side + 2 * bleed:.2f}" '
                f'rx="{corner + bleed:.2f}" ry="{corner + bleed:.2f}" fill="{frame_color}" />'
            )
            # White inner field.
            art.append(
                f'<rect x="{x + fi:.2f}" y="{y + fi:.2f}" '
                f'width="{side - 2 * fi:.2f}" height="{side - 2 * fi:.2f}" '
                f'rx="{FIELD_RADIUS_MM}" ry="{FIELD_RADIUS_MM}" fill="{config.paper_color}" />'
            )
            if config.confetti:
                if mode == "title":
                    render_confetti(art, x, y, side, card_offset + i + 13, ("#ffffff", "#ffffff", "#ffd23f"))
                else:
                    render_confetti(art, x, y, side, i + 97, ("#ffffff", "#ffd23f"))

            text_w = side - 2 * FRAME_INSET_MM - 4.0  # usable text width
            if mode == "title":
                # Offsets scale with the (smaller) Cricut card so nothing crowds
                # the edges of the white field.
                for part in render_text_svg(
                    cx, cy - 0.21 * side, track.artist.upper(), "artist", max_width_mm=text_w, max_chars_per_line=16,
                    char_width_ratios=OSWALD_SEMIBOLD_CHAR_WIDTH, font_size_mm=4.9, letter_spacing_mm=0.4,
                    line3_shift_mm=4.0, line3_line_height_mm=3.8, line3_font_scale=0.75,
                ):
                    art.append(part)
                art.append(
                    f'<text x="{cx}" y="{cy + 0.105 * side:.2f}" text-anchor="middle" '
                    f'class="year">{track.year}</text>'
                )
                for part in render_text_svg(
                    cx, cy + 0.275 * side, track.title, "title", max_width_mm=text_w,
                    char_width_ratios=OSWALD_REGULAR_CHAR_WIDTH, font_size_mm=5.0,
                ):
                    art.append(part)
                # Solid fill so Design Space imports it as a cuttable shape.
                cut.append(
                    f'<rect x="{x:.2f}" y="{y:.2f}" width="{side}" height="{side}" '
                    f'rx="{corner}" ry="{corner}" fill="{config.cut_color}" />'
                )
            else:
                art.append(
                    f'<text x="{cx}" y="{y + 4.0:.2f}" text-anchor="middle" '
                    f'class="caption">{html.escape(config.qr_caption.upper())}</text>'
                )
                qr_path, qr_mm = track.qr_svg()
                qx = x + (side - qr_mm) / 2
                qy = y + (side - qr_mm) / 2 + 1.0
                art.append(f'<g transform="translate({qx:.2f}, {qy:.2f})">')
                art.append(qr_path)
                art.append("</g>")

        # Crosshair alignment marks at the four corners of the card block.
        mark_mm = 4.0
        align: List[str] = []
        for mx, my in [
            (hmargin, vmargin),
            (hmargin + block_w, vmargin),
            (hmargin, vmargin + block_h),
            (hmargin + block_w, vmargin + block_h),
        ]:
            align.append(
                f'<line x1="{mx - mark_mm:.2f}" y1="{my:.2f}"'
                f' x2="{mx + mark_mm:.2f}" y2="{my:.2f}"'
                f' stroke="#888888" stroke-width="0.3" />'
            )
            align.append(
                f'<line x1="{mx:.2f}" y1="{my - mark_mm:.2f}"'
                f' x2="{mx:.2f}" y2="{my + mark_mm:.2f}"'
                f' stroke="#888888" stroke-width="0.3" />'
            )

        # --- Print SVG ---
        print_parts: List[str] = []
        print_parts.append(page_svg_prefix())
        print_parts.append(render_page_style(config))
        render_page_background(print_parts, config)
        # Shift only the printed artwork+alignment marks to compensate a
        # printer/tray registration bias -- never the cut file below, which
        # is positioned in Design Space and never passes through the printer.
        print_parts.append(f'<g transform="translate({config.print_offset_x_mm:.2f}, 0)">')
        print_parts.append('<g id="print">')
        print_parts.extend(art)
        print_parts.append("</g>")
        print_parts.append('<g id="alignment">')
        print_parts.extend(align)
        print_parts.append("</g>")
        print_parts.append("</g>")
        print_parts.append("</svg>")

        # --- Cut SVG (front/title only) ---
        if mode == "title" and cut:
            cut_parts: List[str] = []
            cut_parts.append(page_svg_prefix())
            cut_parts.append(
                f'<rect width="{PAGE_WIDTH_MM}" height="{PAGE_HEIGHT_MM}" fill="white" />'
            )
            cut_parts.append('<g id="cut">')
            cut_parts.extend(cut)
            cut_parts.append("</g>")
            cut_parts.append('<g id="alignment">')
            cut_parts.extend(align)
            cut_parts.append("</g>")
            cut_parts.append("</svg>")
            cut_svg = "\n".join(cut_parts)
        else:
            cut_svg = ""

        return "\n".join(print_parts), cut_svg


def main() -> None:
    # Check if all required tools are available
    check_tool_availability()

    config = Config.load("mkhitsgame.toml")

    os.makedirs("out", exist_ok=True)
    os.makedirs("build", exist_ok=True)

    track_dir = "tracks"
    track_cache = load_track_cache()

    table = Table.new()
    tables: List[Table] = []
    tracks: List[Track] = []
    year_counts: Counter[int] = Counter()
    decade_counts: Counter[int] = Counter()

    for fname in os.listdir(track_dir):
        # Support both FLAC and MP3 files
        if not (fname.lower().endswith(".flac") or fname.lower().endswith(".mp3")):
            continue

        fname_full = os.path.join(track_dir, fname)
        print(f"Processing: {fname}")
        track = Track.load(config, fname_full, track_cache)
        track.encode_to_out()
        tracks.append(track)

    tracks.sort()

    capacity = (CRICUT_COLS * CRICUT_ROWS) if config.cricut else (CARD_WIDTH * CARD_HEIGHT)
    for track in tracks:
        table.append(track)
        year_counts[track.year] += 1
        decade_counts[10 * (track.year // 10)] += 1
        if len(table.cells) >= capacity:
            tables.append(table)
            table = Table.new()

    # Append the final table, which may not be full.
    if not table.is_empty():
        tables.append(table)

    # Print statistics about how many tracks we have per year and per decade,
    # so you can tweak the track selection to make the distribution somewhat
    # more even.
    print("YEAR STATISTICS")
    for year, count in sorted(year_counts.items()):
        print(f"{year}: {count:2} {'#' * count}")

    print("\nDECADE STATISTICS")
    for decade, count in sorted(decade_counts.items()):
        print(f"{decade}s: {count:2} {'#' * count}")

    print("\nTOTAL")
    print(f"{sum(decade_counts.values())} tracks")

    # For every table, write the two pages as svg.
    pdf_inputs: List[str] = []
    card_offset = 0
    for i, table in enumerate(tables):
        p = i + 1
        pdf_inputs.append(f"build/{p}a.svg")
        pdf_inputs.append(f"build/{p}b.svg")
        if config.cricut:
            front_svg, cut_svg = table.render_cricut_svg(config, "title", card_offset)
            back_svg, _ = table.render_cricut_svg(config, "qr", card_offset)
            if cut_svg:
                with open(f"build/{p}_cut.svg", "w", encoding="utf-8") as f:
                    f.write(cut_svg)
        else:
            front_svg = table.render_svg(config, "title", f"{p}a", card_offset)
            back_svg = table.render_svg(config, "qr", f"{p}b", card_offset)
        with open(pdf_inputs[-2], "w", encoding="utf-8") as f:
            f.write(front_svg)
        with open(pdf_inputs[-1], "w", encoding="utf-8") as f:
            f.write(back_svg)
        card_offset += len(table.cells)

    if config.cricut:
        print(
            "\nCRICUT MODE - files written (3x4 = 12 cards / sheet, 53.5mm):"
            "\n  build/<n>a.svg    front artwork  -> print side A on your home printer"
            "\n  build/<n>b.svg    back QR codes  -> print side B (duplex, flip long edge)"
            "\n  build/<n>_cut.svg cut shapes     -> Cricut Design Space (Cut mode only)"
            "\n"
            "\nCut-only workflow (no Cricut printing):"
            "\n  1. Print <n>a.svg + <n>b.svg duplex on your home printer."
            "\n  2. Open <n>_cut.svg in Cricut Design Space."
            "\n     Select all -> set operation to 'Cut' (NOT 'Print then Cut')."
            "\n     Delete the grey alignment-mark lines - they are for your eyes only."
            "\n  3. In Design Space set the design position to X=0, Y=0."
            "\n  4. Place the printed sheet on the Cricut mat so the sheet's"
            "\n     top-left corner sits exactly at the mat's (0, 0) corner mark."
            "\n     The grey crosshairs printed on the sheet show the card-block"
            "\n     corners - check they match the blue rectangles on screen."
            "\n  5. Send to Cricut -> Cut."
        )

    # Combine the svgs into a single pdf for easy printing.
    cmd = build_pdf_command(pdf_inputs)
    subprocess.check_call(cmd)

    save_track_cache(track_cache)


if __name__ == "__main__":
    main()
