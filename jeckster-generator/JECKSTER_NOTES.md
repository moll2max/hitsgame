# Jeckster cards — hitsgame generator

Run the Jeckster generator from the repository root. It shares the local
music library, configuration and output directories with the classic generator.

## What it produces

- **Front (title side):** full-bleed carnival-coloured frame that **cycles card
  to card** (gold → teal → magenta → purple → coral …), a rounded white field,
  the **YEAR** as a big red hero, artist above (uppercase), title below.
- **Back (QR side):** solid **Cologne-red** frame, white field, the QR centered
  for easy phone scanning, and the white caption **"Scan & loss jonn!"** on the
  red band. No artist / title / year on the back (so the answer isn't leaked).
- Cards are **62 mm**, laid out **3 × 4 on A4**, QR page mirrored for duplex —
  identical to upstream. Grid / crop lines are drawn **on top** of the frames so
  they still work as cut guides.

## Setup and generation

Install Python 3.11+, FFmpeg with ffprobe, metaflac, rsvg-convert and the
Oswald font. Put tagged MP3 or FLAC files in `tracks/`. Set `url_prefix` to
your audio hosting directory, including its trailing slash.

```sh
python -m pip install qrcode==7.4.2
python jeckster-generator/mkhitsgame.py
```

Upload `out/*.mp4` to the configured location. Print `build/cards.pdf`
double-sided at actual size, flipping on the long edge.

## mkhitsgame.toml

Your existing keys still work. The **new keys are all optional** (defaults shown).
For the intended look, set the fonts to Oswald:

```toml
url_prefix = "https://example.com/"
font       = "Oswald"      # body (artist/title)
grid       = false         # paper cutter? keep false + crop_marks = true
crop_marks = true

# --- Jeckster (optional) -------------------------------------------------
display_font  = "Oswald"   # year hero + caption
brand_color   = "#cf1f2e"  # Cologne red: back frame, year, caption
paper_color   = "#ffffff"
ink_color     = "#1b1b1f"
qr_caption    = "Scan & loss jonn!"
page_background = "#ffffff"
confetti      = true
# Front frame colours, cycled per card:
accent_palette = ["#f0a92e", "#2c8f86", "#d23f93", "#6b3fa0", "#ec6a3a"]
```

## Notes / tuning

- **Frame thickness, field radius:** `FRAME_INSET_MM` (default 5.0) and
  `FIELD_RADIUS_MM` (3.0) near the top of the file.
- **Type sizes / positions:** see `render_page_style()` and the `"title"` block
  in `Table.render_svg()` (year baseline `cy+6.4`, artist `cy-13`, title `cy+17`).
- **All-red fronts instead of cycling:** set `accent_palette = ["#cf1f2e"]`.
- **Colour by decade instead of per-card:** in the `"title"` block, swap the
  `frame_color = ...` line for
  `frame_color = config.accent_palette[(track.year // 10) % len(config.accent_palette)]`.
- See [the design reference](Jeckster%20Cards%20%28design%20reference%29.html)
  for a preview of the card style.

## Cricut cut-only workflow

Set `cricut = true` in the root configuration and run the generator above.
Each A4 sheet holds up to 12 rounded 53.5 mm cards in three columns and four
rows, with 2 mm gaps and 1 mm bleed.

- Print `build/<n>a.svg` and `build/<n>b.svg` as a duplex pair or use the PDF.
- Import `build/<n>_cut.svg` into Design Space for cutting. Remove the grey
  alignment guides before cutting and keep the design at its original size.
- Adjust `print_offset_x_mm` for horizontal printer drift. Negative values
  move the artwork left. The cut paths stay in place.

## Cricut Print Then Cut

For registration marks, use a matching Design Space template with 12 slots.
After generating the audio and artwork above, run these commands from the
repository root.

```sh
python -m pip install numpy Pillow PyMuPDF
python jeckster-generator/compose_ptc.py "cricut print and cut A4.pdf"
```

Pair corresponding pages of `build/ptc_front.pdf` and `build/ptc_back.pdf`.
Print one pair at actual size and check duplex alignment before printing
the full deck. Use the same Design Space project that produced the template
for cutting.
