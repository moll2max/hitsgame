#!/usr/bin/env python3

# Hitsgame -- Build cards for a music game
# Copyright 2023 Ruud van Asseldonk

# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, version 3.

from __future__ import annotations

import html
import os
import os.path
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

    page_gradient_start: str = "#fff2dd"
    page_gradient_mid: str = "#ffe9ef"
    page_gradient_end: str = "#dff4ff"
    qr_page_background: str = "#f7fbff"

    @staticmethod
    def load(fname: str) -> Config:
        with open(fname, "rb") as f:
            toml = tomllib.load(f)
            return Config(
                url_prefix=toml["url_prefix"],
                font=toml["font"],
                page_gradient_start=toml.get("page_gradient_start", "#fff2dd"),
                page_gradient_mid=toml.get("page_gradient_mid", "#ffe9ef"),
                page_gradient_end=toml.get("page_gradient_end", "#dff4ff"),
                qr_page_background=toml.get("qr_page_background", "#f7fbff"),
                grid=toml["grid"],
                crop_marks=toml["crop_marks"],
            )


def line_break_text(s: str) -> List[str]:
    """
    Line break the artist and title so they (hopefully) fit on a card. This
    is a hack based on string lengths, but it's good enough for most cases.
    """
    if len(s) < 24:
        return [s]

    words = s.split(" ")
    char_count = sum(len(word) for word in words)

    # The starting situation is everything on the first line. We'll try
    # out every possible line break and pick the one with the most even
    # distribution (by characters in the string, not true text width).
    top, bot = " ".join(words), ""
    diff = char_count

    # Try line-breaking between every word.
    for i in range(1, len(words) - 1):
        w1, w2 = words[:i], words[i:]
        t, b = " ".join(w1), " ".join(w2)
        d = abs(len(t) - len(b))
        if d < diff:
            top, bot, diff = t, b, d

    return [top, bot]


def render_text_svg(
    x_mm: float,
    y_mm: float,
    s: str,
    class_: str,
    max_width_mm: float | None = None,
    max_chars_per_line: int = 20,
) -> Iterable[str]:
    """
    Render the artist or title, broken across lines if needed. Line breaking
    is based on character counts, not true text width, so a line can still
    come out wider than the card. When that happens (line longer than
    max_chars_per_line), constrain it with textLength so the SVG renderer
    compresses it to max_width_mm and it stays inside the card's white area.
    """
    lines = line_break_text(s)
    line_height_mm = 6
    h_mm = line_height_mm * len(lines)

    for i, line in enumerate(lines):
        dy_mm = line_height_mm * (1 + i) - h_mm / 2
        fit_attr = (
            f' textLength="{max_width_mm:.1f}" lengthAdjust="spacingAndGlyphs"'
            if max_width_mm is not None and len(line) > max_chars_per_line
            else ""
        )
        yield (
            f'<text x="{x_mm}" y="{y_mm + dy_mm}" text-anchor="middle" '
            f'class="{class_}"{fit_attr}>{html.escape(line)}</text>'
        )


def page_svg_prefix() -> str:
    return (
        f'<svg version="1.1" width="{PAGE_WIDTH_MM}mm" height="{PAGE_HEIGHT_MM}mm" '
        f'viewBox="0 0 {PAGE_WIDTH_MM} {PAGE_HEIGHT_MM}" '
        'xmlns="http://www.w3.org/2000/svg">'
    )


def render_page_style(config: Config) -> str:
    return f"""
            <defs>
              <linearGradient id="pageGlow" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="{config.page_gradient_start}" />
                <stop offset="48%" stop-color="{config.page_gradient_mid}" />
                <stop offset="100%" stop-color="{config.page_gradient_end}" />
              </linearGradient>
            </defs>
            <style>
            text {{ font-family: {config.font}; fill: #1f2933; }}
            .cut-line {{ stroke: #2f3e46; stroke-width: 0.2; }}
            .grid-line {{ stroke: #9aa5ad; stroke-width: 0.16; }}
            .qr-safe-circle {{ fill: #ffffff; }}
            .year {{ font-size: 16px; font-weight: 900; fill: #1f2933; }}
            .artist {{ font-size: 5.2px; font-weight: 700; }}
            .title {{ font-size: 5.2px; font-weight: 500; font-style: italic; fill: #41525f; }}
            .footer {{ font-size: 4.2px; font-weight: 700; letter-spacing: 0.7px; fill: #52606d; }}
            </style>
            """


def render_page_background(parts: List[str], config: Config, mode: Literal["qr"] | Literal["title"]) -> None:
    fill = config.qr_page_background if mode == "qr" else "url(#pageGlow)"
    parts.append(
        f'<rect x="0" y="0" width="{PAGE_WIDTH_MM}" height="{PAGE_HEIGHT_MM}" fill="{fill}" />'
    )


def render_qr_safe_circle(parts: List[str], x_mm: float, y_mm: float, side_mm: float, qr_mm: float) -> None:
    radius_mm = qr_mm / 2 + 4.2
    cx_mm = x_mm + side_mm / 2
    cy_mm = y_mm + side_mm / 2
    parts.append(f'<circle cx="{cx_mm}" cy="{cy_mm}" r="{radius_mm}" class="qr-safe-circle" />')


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
        self, config: Config, mode: Literal["qr"] | Literal["title"], page_footer: str
    ) -> str:
        """
        Render the front of the page as svg. The units are in millimeters.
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
        render_page_background(parts, config, mode)
        if config.grid:
            parts.append(
                f'<rect x="{hmargin_mm}" y="{vmargin_mm}" '
                f'width="{tw_mm}" height="{th_mm}" '
                'fill="transparent" class="grid-line" stroke-linejoin="miter"/>'
            )
        for ix in range(0, self.width + 1):
            x_mm = hmargin_mm + ix * side_mm
            if config.grid and ix > 0 and ix <= self.width:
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
            if config.grid and iy > 0 and iy <= self.height:
                parts.append(
                    f'<line x1="{hmargin_mm}" y1="{y_mm}" '
                    f'x2="{hmargin_mm + tw_mm}" y2="{y_mm}" class="grid-line" />'
                )
            if config.crop_marks:
                parts.append(
                    f'<line x1="{hmargin_mm - 5}" y1="{y_mm}" x2="{hmargin_mm - 1}" y2="{y_mm}" class="cut-line" />'
                    f'<line x1="{hmargin_mm + tw_mm + 1}" y1="{y_mm}" x2="{hmargin_mm + tw_mm + 5}" y2="{y_mm}" class="cut-line" />'
                )

        for i, track in enumerate(self.cells):
            if mode == "qr":
                # Note, we mirror over the x-axis, to match the titles codes
                # when printed double-sided.
                ix = self.width - 1 - (i % self.width)
                iy = i // self.width
                cell_x_mm = hmargin_mm + ix * side_mm
                cell_y_mm = vmargin_mm + iy * side_mm
                qr_path, qr_mm = track.qr_svg()
                render_qr_safe_circle(parts, cell_x_mm, cell_y_mm, side_mm, qr_mm)
                # I'm lazy so we center the QR codes, we don't resize them. If
                # the urls get longer, then the QR codes will cover a larger
                # area of the cards.
                x_mm = cell_x_mm + (side_mm - qr_mm) / 2
                y_mm = cell_y_mm + (side_mm - qr_mm) / 2
                parts.append(f'<g transform="translate({x_mm}, {y_mm})">')
                parts.append(qr_path)
                parts.append(f"</g>")

            if mode == "title":
                ix = i % self.width
                iy = i // self.width
                cell_x_mm = hmargin_mm + ix * side_mm
                cell_y_mm = vmargin_mm + iy * side_mm
                x_mm = cell_x_mm + 0.5 * side_mm
                y_mm = cell_y_mm + 0.5 * side_mm
                parts.append(
                    f'<text x="{x_mm}" y="{y_mm + 6.8}" text-anchor="middle" '
                    f'class="year">{track.year}</text>'
                )
                text_w_mm = side_mm - 2 * CARD_INSET_MM - 4.0
                for part in render_text_svg(x_mm, y_mm - 17, track.artist, "artist", max_width_mm=text_w_mm):
                    parts.append(part)
                for part in render_text_svg(x_mm, y_mm + 23, track.title, "title", max_width_mm=text_w_mm):
                    parts.append(part)

        parts.append(
            f'<text x="{PAGE_WIDTH_MM - hmargin_mm}" y="{PAGE_HEIGHT_MM - 6.5}" text-anchor="end" '
            f'class="footer">A4 PRINT READY · {html.escape(page_footer)}</text>'
        )

        parts.append("</svg>")

        return "\n".join(parts)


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
    for track in tracks:
        table.append(track)
        year_counts[track.year] += 1
        decade_counts[10 * (track.year // 10)] += 1

        if table.is_full():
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
    for i, table in enumerate(tables):
        p = i + 1
        pdf_inputs.append(f"build/{p}a.svg")
        pdf_inputs.append(f"build/{p}b.svg")
        with open(pdf_inputs[-2], "w", encoding="utf-8") as f:
            f.write(table.render_svg(config, "title", f"{p}a"))
        with open(pdf_inputs[-1], "w", encoding="utf-8") as f:
            f.write(table.render_svg(config, "qr", f"{p}b"))

    # Combine the svgs into a single pdf for easy printing.
    cmd = build_pdf_command(pdf_inputs)
    subprocess.check_call(cmd)
    save_track_cache(track_cache)


if __name__ == "__main__":
    main()
