# Jeckster cards — hitsgame generator

A drop-in replacement for `mkhitsgame.py` that renders the **Jeckster** (Cologne
Karneval) card design. All of the upstream audio / metadata / encoding logic is
**unchanged** — only the SVG drawing was replaced, so your existing workflow,
`tracks/` folder, caching and double-sided layout all work exactly as before.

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

## Install

```
# 1. Drop this file in over your existing mkhitsgame.py
cp jeckster-generator/mkhitsgame.py /path/to/hitsgame/mkhitsgame.py

# 2. Make sure the Oswald font is installed (the year hero + caption use it).
#    Linux:  sudo apt install fonts-oswald     (or copy the .ttf into ~/.fonts && fc-cache)
#    macOS:  install Oswald from Google Fonts via Font Book
#    Then check it's visible to the renderer:
fc-list | grep -i oswald
```

Same software deps as upstream: Python ≥ 3.11 with `qrcode==7.4.2`, `ffmpeg`,
`rsvg-convert` (librsvg), and `metaflac` for FLAC.

## Run

Unchanged:

```
./mkhitsgame.py
# -> build/cards.pdf  (print this, double-sided, flip on the LONG edge)
# -> out/*.mp4        (upload to your webserver under url_prefix)
```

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
- A visual reference of the design lives in `Jeckster Cards.html` (the deck I
  built with you). `jeckster-generator/Sheet Preview.html` shows a mock A4 sheet.

## Cricut "Print then Cut" mode

Set `cricut = true` in `mkhitsgame.toml` to switch the output to a Cricut-ready
layout: a **centred 3×4 block of rounded 57 mm cards** per A4 sheet (12 cards),
with **1 mm bleed**, a separate **cut-line layer** on the fronts, the backs
**mirrored** for duplex, and **no crop marks / grid** (the wide white margins
are left empty for the registration marks Cricut prints itself). The cards are
57 mm (not 62) so 3 columns fit the A4 Print-then-Cut usable width — about
**7.2 in / 183 mm** on Explore 3 and newer (3 × 62 = 186 mm would overrun it; 3 ×
57 + gaps + bleed ≈ 179 mm fits with margin). `jeckster-generator/Cricut Sheet
Preview.html` shows exactly what a sheet looks like.

```toml
cricut    = true
cut_color = "#1f6fff"
```

Running `./mkhitsgame.py` then writes, per sheet:

- `build/<n>a.svg` — **front** (art + 6 rounded cut lines)
- `build/<n>b.svg` — **back** (QR side, mirrored)

### Double-sided workflow (duplex-print, Cricut cuts both)

Cricut Print-then-Cut prints + cuts in **one Design Space session** and is
single-sided, so do this:

1. In Design Space → **Settings**, set the Print-then-Cut page size to **A4**,
   and run **Calibration → Print Then Cut** once.
2. **Upload `build/1a.svg`** (front). It comes in as the card art plus 6
   rounded rectangles. Select the **art** and **Flatten** it into one
   Print-then-Cut image; make sure the 6 rounded rectangles are set to
   **Cut** (Operation = Basic Cut). Don't resize or re-centre it.
3. **Make It → Print.** Use your **best/highest** quality, A4, "actual size"
   (100%, no fit-to-page). Cricut prints the front **with its registration
   marks**.
4. **Duplex the back:** feed that printed sheet back into your printer and print
   `build/1b.svg` on the reverse at **100% / actual size**, same A4 orientation.
   Because 1b is the mirror of 1a at the identical layout, the backs land behind
   the fronts (flip on the **long edge**). The 1 mm bleed hides small drift.
5. Put the sheet on the mat, **Continue**, and let the machine cut — it reads the
   front registration marks and cuts the rounded cards through **both** layers.

Tips
- Run one **test sheet** first to dial in your printer's duplex alignment.
- Matte paper scans most reliably; keep the page **margins white** (don't add
  anything out there) so the sensor finds the registration marks.
- Prefer gluing two single-sided sheets instead? Print `1a.svg` and `1b.svg` as
  two separate Print-then-Cut jobs, cut both, and glue back-to-back.
- More/less per sheet, card size or gaps: `CRICUT_CARD_SIDE_MM` (57),
  `CRICUT_COLS` (3), `CRICUT_ROWS` (4), `CRICUT_GAP_MM`, `CRICUT_BLEED_MM`,
  `CARD_CORNER_MM` near the top of the file. Keeping 62 mm? Then use 2 columns
  (8/sheet) on A4, or switch to A3 for a 62 mm 3×4.
