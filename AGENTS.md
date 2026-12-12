# AGENTS.md

## Purpose

This repository builds printable "Hitsgame" cards from a local music library.
The main workflow reads tagged audio files from `tracks/`, generates QR-coded
card artwork in `build/`, and writes anonymized output audio files to `out/`.

## Project Layout

- `songs.csv`: Editable catalog for all generators. Preserve manual corrections.
- `songs.py`: Catalog sync, validation, statistics and audio hashes.
- `jeckster-generator/mkhitsgame.py`: Jeckster artwork and Cricut generator.
- `mkhitsgame.py`: Classic non-interactive generator.
- `mkhitsgame_interactive.py`: Interactive variant with metadata-repair flows.
- `ffmpeg_utils.py`: FFmpeg and metadata helper utilities.
- `mkhitsgame.toml`: Local runtime configuration.
- `tracks/`: Input audio library.
- `build/`: Generated SVG/PDF artifacts.
- `out/`: Generated anonymized audio output.
- `test_*.py`: Small regression scripts.
- `vcpkg/`: Vendored third-party dependency tree; do not modify unless the task
  is explicitly about `vcpkg`.

## Environment

- Primary language: Python 3.11+.
- Config is read with `tomllib`, so Python 3.11 or newer is expected.
- External tools used by the scripts:
  - `ffmpeg`
  - `ffprobe`
  - `metaflac`
  - `rsvg-convert`
- Python dependency:
  - `qrcode==7.4.2`
- Nix usage from the README:
  - `nix develop --command ./mkhitsgame.py`

## Common Commands

- Run the main generator:
  - `python .\mkhitsgame.py`
- Run the interactive generator:
  - `python .\mkhitsgame_interactive.py`
- Run lightweight regression scripts:
  - `python -m unittest test_songs`
  - `python .\test_date_fix.py`
  - `python .\test_ffmpeg_fix.py`

## Working Agreements

- Prefer minimal, targeted changes. This project is small and mostly script-based.
- Preserve the existing straightforward style; avoid unnecessary abstractions.
- Treat `build/`, `out/`, and timestamped `song_list_*.txt` / `song_list_*.csv`
  files as generated artifacts unless the task is specifically about them.
- Avoid editing `mkhitsgame.toml` unless the task is explicitly about local
  configuration.
- Do not modify `tracks/` content as part of code changes.
- Do not change `vcpkg/` unless the user explicitly asks for it.

## Testing Guidance

- Prefer the smallest verification step that matches the change.
- For pure logic changes, run the most relevant `test_*.py` script.
- For end-to-end changes, be aware that running the generators can rewrite
  generated outputs in `build/`, `out/`, and song list reports.
- If external tools are missing, note that clearly instead of guessing.

## Notes For Agents

- The repo contains local/generated data and may have a dirty worktree.
  Do not revert unrelated changes.
- The interactive script includes user-facing prompts; preserve that behavior.
- `mkhitsgame.py` currently supports both FLAC and MP3 inputs.
- `CONTRIBUTING.md` says upstream contributions should be human-authored and
  formatted with `black`. If preparing changes for upstream, keep that in mind.
