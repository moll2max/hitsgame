#!/usr/bin/env python3

# Hitsgame -- Build cards for a music game (Interactive Version)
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

from typing import Dict, Iterable, List, Literal, NamedTuple, Tuple, Optional
from collections import Counter

from qrcode.image.svg import SvgPathImage  # type: ignore

# Import improved FFmpeg utilities
from ffmpeg_utils import update_mp3_metadata_robust, diagnose_ffmpeg_issue, get_mp3_metadata_info


PAGE_WIDTH_MM = 210.0
PAGE_HEIGHT_MM = 297.0
CARD_SIDE_MM = 62.0
CARD_RADIUS_MM = 4.0
CARD_INSET_MM = 2.4
CARD_WIDTH = 3
CARD_HEIGHT = 4
FOOTER_MARGIN_MM = 12.0
TRACK_CACHE_PATH = os.path.join("build", "track_cache.json")


def extract_valid_year(fname: str, date_value: str, raw_tags: Dict[str, str]) -> Optional[int]:
    """
    Extract a valid 4-digit year from the date field.
    If the date is invalid, prompt the user for a valid year.
    Returns None if the user chooses to skip the file.
    """
    # Try to extract a 4-digit year from the date string
    import re
    
    # Look for a 4-digit year in the date string
    year_match = re.search(r'\b(19|20)\d{2}\b', date_value)
    
    if year_match:
        year = int(year_match.group())
        # Reasonable year range check
        if 1800 <= year <= 2030:
            return year
    
    # If we get here, the date is invalid
    print(f"\n⚠️  INVALID DATE FORMAT: {os.path.basename(fname)}")
    print(f"Current date value: '{date_value}'")
    print("Expected format: A 4-digit year (e.g., 1985, 2023)")
    
    if raw_tags:
        print("\nOther available metadata that might contain the year:")
        for i, (key, value) in enumerate(raw_tags.items(), 1):
            # Look for anything that might contain a year
            if re.search(r'\b(19|20)\d{2}\b', str(value)):
                display_value = value if len(value) <= 50 else value[:47] + "..."
                print(f"  {i}. {key}: {display_value} ← Contains year!")
            else:
                display_value = value if len(value) <= 50 else value[:47] + "..."
                print(f"  {i}. {key}: {display_value}")
    
    print("\nOptions:")
    print("1. Enter the correct year manually")
    print("2. Use a different metadata field for the year")
    print("3. Skip this file")
    print("4. Quit")
    
    while True:
        choice = input("\nChoose option (1-4): ").strip()
        
        if choice == "1":
            year_input = input("Enter the correct year (e.g., 1985): ").strip()
            try:
                year = int(year_input)
                if 1950 <= year <= 2030:
                    # Update the metadata with the correct year
                    if update_mp3_tag(fname, "DATE", str(year)):
                        return year
                    else:
                        print("Failed to update metadata. Try again or choose a different option.")
                else:
                    print("Please enter a year between 1950 and 2030.")
            except ValueError:
                print("Please enter a valid 4-digit year.")
        
        elif choice == "2":
            if not raw_tags:
                print("No other metadata fields available!")
                continue
            
            print("Which field contains the correct year?")
            tag_list = list(raw_tags.keys())
            for i, key in enumerate(tag_list, 1):
                display_value = raw_tags[key] if len(raw_tags[key]) <= 50 else raw_tags[key][:47] + "..."
                print(f"  {i}. {key}: {display_value}")
            
            try:
                tag_choice = int(input("Enter field number: ").strip()) - 1
                if 0 <= tag_choice < len(tag_list):
                    chosen_tag = tag_list[tag_choice]
                    chosen_value = raw_tags[chosen_tag]
                    
                    # Try to extract year from the chosen field
                    year_match = re.search(r'\b(19|20)\d{2}\b', chosen_value)
                    if year_match:
                        year = int(year_match.group())
                        print(f"Extracted year: {year}")
                        
                        # Update the DATE field with the extracted year
                        if update_mp3_tag(fname, "DATE", str(year)):
                            return year
                        else:
                            print("Failed to update metadata. Try again.")
                    else:
                        print(f"Could not find a valid year in '{chosen_value}'")
                        print("Please manually enter the year or try a different field.")
                else:
                    print("Invalid choice!")
            except ValueError:
                print("Please enter a valid number!")
        
        elif choice == "3":
            print(f"Skipping {os.path.basename(fname)}")
            return None
        
        elif choice == "4":
            print("Quitting...")
            sys.exit(0)
        
        else:
            print("Invalid choice! Please enter 1, 2, 3, or 4.")


def generate_song_list_report(tracks: List[Track]) -> None:
    """
    Generate a comprehensive report of all processed songs.
    """
    from datetime import datetime
    
    # Sort tracks by year, then by artist, then by title
    sorted_tracks = sorted(tracks, key=lambda t: (t.year, t.artist.lower(), t.title.lower()))
    
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report_filename = f"song_list_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    
    try:
        with open(report_filename, 'w', encoding='utf-8') as f:
            # Header
            f.write("HITSGAME - PROCESSED SONGS REPORT\n")
            f.write("=" * 50 + "\n")
            f.write(f"Generated: {timestamp}\n")
            f.write(f"Total songs: {len(tracks)}\n")
            f.write("=" * 50 + "\n\n")
            
            # Summary statistics
            f.write("SUMMARY STATISTICS\n")
            f.write("-" * 20 + "\n")
            
            # Year distribution
            year_counts = {}
            decade_counts = {}
            for track in tracks:
                year_counts[track.year] = year_counts.get(track.year, 0) + 1
                decade = (track.year // 10) * 10
                decade_counts[decade] = decade_counts.get(decade, 0) + 1
            
            f.write(f"Year range: {min(year_counts.keys())} - {max(year_counts.keys())}\n")
            f.write(f"Most represented year: {max(year_counts, key=year_counts.get)} ({year_counts[max(year_counts, key=year_counts.get)]} songs)\n")
            
            # Artist statistics
            artist_counts = {}
            for track in tracks:
                artist_counts[track.artist] = artist_counts.get(track.artist, 0) + 1
            
            f.write(f"Total artists: {len(artist_counts)}\n")
            most_common_artist = max(artist_counts, key=artist_counts.get)
            f.write(f"Most represented artist: {most_common_artist} ({artist_counts[most_common_artist]} songs)\n")
            f.write("\n")
            
            # Decade breakdown
            f.write("DECADE BREAKDOWN\n")
            f.write("-" * 16 + "\n")
            for decade in sorted(decade_counts.keys()):
                count = decade_counts[decade]
                bar = "#" * count
                f.write(f"{decade}s: {count:2d} {bar}\n")
            f.write("\n")
            
            # Year breakdown (top 10 years)
            f.write("TOP 10 YEARS\n")
            f.write("-" * 12 + "\n")
            top_years = sorted(year_counts.items(), key=lambda x: x[1], reverse=True)[:10]
            for year, count in top_years:
                bar = "#" * count
                f.write(f"{year}: {count:2d} {bar}\n")
            f.write("\n")
            
            # Artist breakdown (top 10 artists)
            f.write("TOP 10 ARTISTS\n")
            f.write("-" * 14 + "\n")
            top_artists = sorted(artist_counts.items(), key=lambda x: x[1], reverse=True)[:10]
            for artist, count in top_artists:
                # Truncate long artist names
                display_artist = artist if len(artist) <= 30 else artist[:27] + "..."
                bar = "#" * count
                f.write(f"{display_artist:<30} {count:2d} {bar}\n")
            f.write("\n")
            
            # Complete song list
            f.write("COMPLETE SONG LIST\n")
            f.write("=" * 18 + "\n")
            f.write("Format: [Year] Artist - Title (UID: filename)\n")
            f.write("-" * 60 + "\n")
            
            current_year = None
            for i, track in enumerate(sorted_tracks, 1):
                # Add year separator
                if current_year != track.year:
                    if current_year is not None:
                        f.write("\n")
                    f.write(f"\n=== {track.year} ===\n")
                    current_year = track.year
                
                # Format: [Year] Artist - Title (UID: md5sum)
                f.write(f"[{track.year}] {track.artist} - {track.title}\n")
                f.write(f"     UID: {track.md5sum}\n")
                f.write(f"     File: {os.path.basename(track.fname)}\n")
                f.write(f"     URL: {track.url}\n")
                f.write("\n")
            
            # Technical details
            f.write("\n" + "=" * 50 + "\n")
            f.write("TECHNICAL DETAILS\n")
            f.write("=" * 16 + "\n")
            f.write(f"Output directory: out/\n")
            f.write(f"Build directory: build/\n")
            f.write(f"Card format: {len(sorted_tracks)} cards total\n")
            f.write(f"Cards per page: 12 (3x4 grid)\n")
            f.write(f"Total pages: {(len(sorted_tracks) + 11) // 12}\n")
            f.write("\nNote: Each song has a unique UID (MD5 hash) that corresponds\n")
            f.write("to its audio file in the out/ directory for the game system.\n")
        
        print(f"\u2713 Song list report generated: {report_filename}")
        print(f"  Contains {len(tracks)} songs with complete details")
        
    except Exception as e:
        print(f"\u26a0️  Could not generate song list report: {e}")


def generate_csv_export(tracks: List[Track]) -> None:
    """
    Generate a CSV file with all song data for easy import into spreadsheets.
    """
    from datetime import datetime
    import csv
    
    # Sort tracks by year, then by artist, then by title
    sorted_tracks = sorted(tracks, key=lambda t: (t.year, t.artist.lower(), t.title.lower()))
    
    csv_filename = f"song_list_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    
    try:
        with open(csv_filename, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            
            # Header row
            writer.writerow([
                'Year', 
                'Artist', 
                'Title', 
                'UID', 
                'Filename', 
                'URL',
                'Output_File'
            ])
            
            # Data rows
            for track in sorted_tracks:
                writer.writerow([
                    track.year,
                    track.artist,
                    track.title,
                    track.md5sum,
                    os.path.basename(track.fname),
                    track.url,
                    track.out_fname()
                ])
        
        print(f"\u2713 CSV export generated: {csv_filename}")
        print(f"  Contains {len(tracks)} songs in spreadsheet format")
        
    except Exception as e:
        print(f"\u26a0️  Could not generate CSV export: {e}")


def check_tool_availability():
    """
    Check if required tools are available.
    """
    tools = {
        'ffprobe': shutil.which('ffprobe'),
        'ffmpeg': shutil.which('ffmpeg'),
        'metaflac': shutil.which('metaflac'),
        'rsvg-convert': shutil.which('rsvg-convert')
    }
    
    # Required tools
    required_tools = ['ffprobe', 'ffmpeg', 'metaflac']
    missing_required = [tool for tool in required_tools if tools[tool] is None]
    
    if missing_required:
        print(f"Error: The following required tools are not found in PATH: {', '.join(missing_required)}")
        print("Please install FFmpeg and FLAC tools and ensure they are in your PATH.")
        print("For Windows:")
        print("  - FFmpeg: Download from https://ffmpeg.org/download.html")
        print("  - FLAC tools: Download from https://xiph.org/flac/download.html")
        print("  - Or install via chocolatey: choco install ffmpeg flac")
        print("  - Or install via winget: winget install FFmpeg.FFmpeg && winget install FLAC.FLAC")
        sys.exit(1)
    
    # Optional tool warning
    if tools['rsvg-convert'] is None:
        print("Warning: rsvg-convert not found. SVG files will be created but PDF generation will be skipped.")
        print("To generate PDF: install librsvg (e.g., via chocolatey: choco install rsvg-convert)")
        print()
    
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


def fix_mp3_metadata(fname: str, missing_tag: str, raw_tags: Dict[str, str]) -> bool:
    """
    Interactive function to fix MP3 metadata using improved ffmpeg utilities.
    Returns True if metadata was fixed, False if user wants to skip.
    """
    print(f"\n=== FIXING METADATA FOR: {os.path.basename(fname)} ===")
    print(f"Missing tag: {missing_tag}")
    
    # Get comprehensive metadata info
    metadata_info, info_success = get_mp3_metadata_info(fname)
    
    if info_success and metadata_info.get('format_tags'):
        print("\nFile information:")
        print(f"  Duration: {metadata_info.get('duration', 'Unknown')} seconds")
        print(f"  Bitrate: {metadata_info.get('bitrate', 'Unknown')} bps")
        print(f"  Codec: {metadata_info.get('codec', 'Unknown')}")
        
        format_tags = metadata_info['format_tags']
        print("\nAvailable tags in this file:")
        for i, (key, value) in enumerate(format_tags.items(), 1):
            # Truncate very long values for display
            display_value = value if len(value) <= 50 else value[:47] + "..."
            print(f"  {i}. {key}: {display_value}")
        
        # Update raw_tags with the comprehensive info
        raw_tags.update(format_tags)
    elif raw_tags:
        print("\nAvailable tags in this file:")
        for i, (key, value) in enumerate(raw_tags.items(), 1):
            # Truncate very long values for display
            display_value = value if len(value) <= 50 else value[:47] + "..."
            print(f"  {i}. {key}: {display_value}")
    else:
        print("  No metadata tags found in this file.")
        
    print(f"\nOptions:")
    print(f"1. Use an existing tag for {missing_tag}")
    print(f"2. Enter new value for {missing_tag}")
    print(f"3. Skip this file")
    print(f"4. Run diagnostics")
    print(f"5. Quit")
    
    while True:
        choice = input(f"\nChoose option (1-5): ").strip()
        
        if choice == "1":
            if not raw_tags:
                print("No existing tags to choose from!")
                continue
                
            print(f"Which tag should be used for {missing_tag}?")
            tag_list = list(raw_tags.keys())
            for i, key in enumerate(tag_list, 1):
                display_value = raw_tags[key] if len(raw_tags[key]) <= 50 else raw_tags[key][:47] + "..."
                print(f"  {i}. {key}: {display_value}")
                
            try:
                tag_choice = int(input("Enter tag number: ").strip()) - 1
                if 0 <= tag_choice < len(tag_list):
                    chosen_tag = tag_list[tag_choice]
                    new_value = raw_tags[chosen_tag]
                    return update_mp3_tag(fname, missing_tag, new_value)
                else:
                    print("Invalid choice!")
            except ValueError:
                print("Please enter a valid number!")
                
        elif choice == "2":
            new_value = input(f"Enter new value for {missing_tag}: ").strip()
            if new_value:
                return update_mp3_tag(fname, missing_tag, new_value)
            else:
                print("Empty value not allowed!")
                
        elif choice == "3":
            print(f"Skipping {os.path.basename(fname)}")
            return False
            
        elif choice == "4":
            print(f"\n🔍 Running diagnostics for: {os.path.basename(fname)}")
            print("-" * 50)
            try:
                diagnose_ffmpeg_issue(fname)
            except Exception as e:
                print(f"Diagnostics failed: {e}")
            print("-" * 50)
            print("Press Enter to continue...")
            input()
            
        elif choice == "5":
            print("Quitting...")
            sys.exit(0)
            
        else:
            print("Invalid choice! Please enter 1, 2, 3, 4, or 5.")


def warn_if_misleading_audio_extension(fname: str) -> None:
    """
    Warn when the file extension does not match the detected media container.
    """
    if not fname.lower().endswith(".mp3"):
        return

    metadata_info, info_success = get_mp3_metadata_info(fname)
    if not info_success:
        return

    format_name = metadata_info.get("format_name", "")
    formats = set(str(format_name).split(","))
    if {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"} & formats:
        print(f"\n⚠️  CONTAINER MISMATCH: {os.path.basename(fname)}")
        print("This file is named .mp3, but FFmpeg detected an MP4/M4A-style container.")
        print(f"Detected format: {format_name}")
        print("Metadata updates will use the detected container settings.")


def update_mp3_tag(fname: str, tag_name: str, value: str) -> bool:
    """
    Update MP3 metadata using improved ffmpeg utilities with robust error handling.
    """
    print(f"Updating {tag_name} to: {value}")
    
    # Try the robust metadata update first
    success = update_mp3_metadata_robust(fname, tag_name, value, debug=False)
    
    if success:
        print(f"✓ Successfully updated {tag_name}")
        backup_fname = fname + ".backup"
        if os.path.exists(backup_fname):
            print(f"  Backup saved as: {os.path.basename(backup_fname)}")
        return True
    else:
        print(f"✗ Error updating metadata")
        print(f"\n🔍 Running diagnostics for: {os.path.basename(fname)}")
        print("-" * 40)
        
        # Run diagnostics to help identify the issue
        try:
            diagnose_ffmpeg_issue(fname)
        except Exception as e:
            print(f"Diagnostics failed: {e}")
        
        print("-" * 40)
        print("💡 Possible solutions:")
        print("  1. Check if the file is corrupted")
        print("  2. Verify FFmpeg installation")
        print("  3. Try renaming the file to remove special characters")
        print("  4. Check file permissions")
        
        return False


class Track(NamedTuple):
    year: int
    fname: str
    title: str
    artist: str
    md5sum: str
    url: str

    @staticmethod
    def load_interactive(
        config: Config, fname: str, cache: Dict[str, Dict[str, object]] | None = None
    ) -> Optional[Track]:
        """
        Create a track from an input filename with interactive metadata fixing.
        Returns None if the file should be skipped.
        """
        if cache is not None:
            cached_track = get_cached_track(cache, config, fname)
            if cached_track is not None:
                return cached_track

        warn_if_misleading_audio_extension(fname)
        md5sum, tags, raw_tags = get_audio_metadata(fname)
        title = tags.get("TITLE")
        artist = tags.get("ARTIST")
        date = tags.get("ORIGINALDATE", tags.get("DATE"))
        
        # Interactive fixing for missing tags
        if title is None:
            if not fix_mp3_metadata(fname, "TITLE", raw_tags):
                return None
            # Re-read metadata after fixing
            md5sum, tags, raw_tags = get_audio_metadata(fname)
            title = tags.get("TITLE")
            
        if artist is None:
            if not fix_mp3_metadata(fname, "ARTIST", raw_tags):
                return None
            # Re-read metadata after fixing
            md5sum, tags, raw_tags = get_audio_metadata(fname)
            artist = tags.get("ARTIST")
            
        if date is None:
            if not fix_mp3_metadata(fname, "DATE", raw_tags):
                return None
            # Re-read metadata after fixing
            md5sum, tags, raw_tags = get_audio_metadata(fname)
            date = tags.get("ORIGINALDATE", tags.get("DATE"))

        # Validate and fix date format
        if date is not None:
            # Try to extract a valid year from the date
            year = extract_valid_year(fname, date, raw_tags)
            if year is None:
                return None
        else:
            year = None

        # Final check
        if title is None or artist is None or date is None or year is None:
            print(f"✗ Still missing required metadata after fixing. Skipping {fname}")
            return None

        url = config.url_prefix + md5sum + ".mp4"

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


def render_text_svg(x_mm: float, y_mm: float, s: str, class_: str) -> Iterable[str]:
    """
    Render the artist or title, broken across lines if needed.
    """
    lines = line_break_text(s)
    line_height_mm = 6
    h_mm = line_height_mm * len(lines)

    for i, line in enumerate(lines):
        dy_mm = line_height_mm * (1 + i) - h_mm / 2
        yield (
            f'<text x="{x_mm}" y="{y_mm + dy_mm}" text-anchor="middle" '
            f'class="{class_}">{html.escape(line)}</text>'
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
            text {{ font-family: {config.font!r}; fill: #1f2933; }}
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
    return ["rsvg-convert", "--format=pdf", "--output=build/cards.pdf", *pdf_inputs]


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
                for part in render_text_svg(x_mm, y_mm - 17, track.artist, "artist"):
                    parts.append(part)
                for part in render_text_svg(x_mm, y_mm + 23, track.title, "title"):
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

    # Get list of audio files
    audio_files = []
    for fname in os.listdir(track_dir):
        if fname.lower().endswith(".flac") or fname.lower().endswith(".mp3"):
            audio_files.append(fname)
    
    audio_files.sort()  # Process in alphabetical order
    
    print(f"Found {len(audio_files)} audio files to process.")
    print("Processing files one by one. You can fix metadata as needed.\n")

    for i, fname in enumerate(audio_files, 1):
        fname_full = os.path.join(track_dir, fname)
        print(f"\n[{i}/{len(audio_files)}] Processing: {fname}")
        
        track = Track.load_interactive(config, fname_full, track_cache)
        if track is None:
            print(f"Skipped: {fname}")
            continue
            
        print(f"✓ Successfully processed: {track.title} by {track.artist} ({track.year})")
        track.encode_to_out()
        tracks.append(track)

    if not tracks:
        print("\nNo tracks were successfully processed. Exiting.")
        return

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
    print("\n" + "="*50)
    print("YEAR STATISTICS")
    for year, count in sorted(year_counts.items()):
        print(f"{year}: {count:2} {'#' * count}")

    print("\nDECADE STATISTICS")
    for decade, count in sorted(decade_counts.items()):
        print(f"{decade}s: {count:2} {'#' * count}")

    print("\nTOTAL")
    print(f"{sum(decade_counts.values())} tracks processed successfully")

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

    print(f"\n✓ Generated {len(pdf_inputs)} SVG files in build/ directory")
    
    # Generate song list report
    generate_song_list_report(tracks)
    generate_csv_export(tracks)
    
    # Try to combine the svgs into a single pdf for easy printing.
    if shutil.which('rsvg-convert'):
        try:
            print(f"Generating PDF with {len(tables)} pages...")
            cmd = build_pdf_command(pdf_inputs)
            subprocess.check_call(cmd)
            print("✓ PDF generated: build/cards.pdf")
        except subprocess.CalledProcessError as e:
            print(f"✗ Error generating PDF: {e}")
            print("SVG files are available in build/ directory")
    else:
        print("ℹ️  PDF generation skipped (rsvg-convert not available)")
        print("   You can manually convert SVG files to PDF or install rsvg-convert")
        print("   SVG files are ready in build/ directory:")
        for svg_file in pdf_inputs:
            print(f"     {svg_file}")
    save_track_cache(track_cache)


if __name__ == "__main__":
    main()
