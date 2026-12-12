#!/usr/bin/env python3

# Compose our real card artwork into a Cricut Design Space Print-Then-Cut
# export, in place of the placeholder rectangles Design Space drew there.
#
# Why this exists: Design Space's Print-Then-Cut registration marks are a
# closed, undocumented format -- there's no way for us to generate marks the
# machine's camera will trust (see conversation history / web research).
# But the camera calibration only reads the marks; it never re-checks that
# the printed pixels under them match what Design Space originally rendered.
# So instead of generating marks ourselves, we take a real PTC export (which
# already has genuine, camera-valid marks) and paint our own card art over
# the placeholder card rectangles, leaving the marks and page geometry
# completely untouched. The Design Space *project* used to create the
# template stays the reusable "cut" definition for every sheet -- only the
# print step changes per sheet.
#
# Usage: python jeckster-generator/compose_ptc.py <template.pdf>
# Reads mkhitsgame.toml + tracks/ (same as the main generator) and writes
# build/ptc_front.pdf (one page per sheet, title/QR-safe side) and
# build/ptc_back.pdf (one page per sheet, QR side), both duplex-flip-ready.

from __future__ import annotations

import html
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
from typing import List, Tuple

import numpy as np
import pymupdf as fitz  # type: ignore
from PIL import Image

# Import the main generator as a module so we reuse its Config/Track/Table
# classes and per-card drawing helpers instead of duplicating them.
_spec = importlib.util.spec_from_file_location(
    "jeckster_mkhitsgame", os.path.join(os.path.dirname(__file__), "mkhitsgame.py")
)
jm = importlib.util.module_from_spec(_spec)
sys.modules["jeckster_mkhitsgame"] = jm
_spec.loader.exec_module(jm)  # type: ignore

DPI = 300.0
MM_PER_PX = 25.4 / DPI


def find_card_slots_px(image: Image.Image) -> List[Tuple[int, int, int, int]]:
    """
    Locate the placeholder card rectangles (solid Cricut cut-file blue) in
    the template image, in reading order (row-major). Returns pixel boxes
    (x0, y0, x1, y1), end-exclusive.
    """
    arr = np.array(image.convert("RGB"))
    r = arr[:, :, 0].astype(int)
    g = arr[:, :, 1].astype(int)
    b = arr[:, :, 2].astype(int)
    mask = (b > 200) & (r < 100) & (g > 60) & (g < 180)

    def runs(has_any: np.ndarray) -> List[Tuple[int, int]]:
        out = []
        in_run = False
        start = 0
        for i, v in enumerate(has_any):
            if v and not in_run:
                start, in_run = i, True
            if not v and in_run:
                out.append((start, i))
                in_run = False
        if in_run:
            out.append((start, len(has_any)))
        return out

    col_runs = runs(mask.any(axis=0))
    row_runs = runs(mask.any(axis=1))
    if not col_runs or not row_runs:
        raise RuntimeError("No placeholder card rectangles found in template image")

    slots = []
    for y0, y1 in row_runs:
        for x0, x1 in col_runs:
            slots.append((x0, y0, x1, y1))
    return slots


def render_one_card_png(
    track,
    mode: str,
    frame_color: str,
    config,
    card_offset_i: int,
    bleed: float,
    out_path: str,
) -> None:
    """
    Render a single card (front or back) as its own small SVG, matching the
    exact drawing logic used for the full-sheet Cricut layout, then
    rasterize it at DPI to exactly cover one template slot (plus `bleed` so
    it fully overpaints the placeholder and any hairline gap to neighbouring
    cards, without encroaching past their own true cut line -- see
    `main()` for how bleed is sized from the template's actual slot gaps).
    """
    side = jm.CRICUT_CARD_SIDE_MM
    corner = jm.CARD_CORNER_MM
    fi = jm.FRAME_INSET_MM
    full = side + 2 * bleed
    x, y = bleed, bleed  # card top-left in local (bled) SVG space
    cx, cy = x + side / 2, y + side / 2

    parts: List[str] = [
        f'<svg version="1.1" width="{full}mm" height="{full}mm" '
        f'viewBox="0 0 {full} {full}" xmlns="http://www.w3.org/2000/svg">',
        jm.render_page_style(config),
        f'<rect x="{x - bleed:.2f}" y="{y - bleed:.2f}" '
        f'width="{side + 2 * bleed:.2f}" height="{side + 2 * bleed:.2f}" '
        f'rx="{corner + bleed:.2f}" ry="{corner + bleed:.2f}" fill="{frame_color}" />',
        f'<rect x="{x + fi:.2f}" y="{y + fi:.2f}" '
        f'width="{side - 2 * fi:.2f}" height="{side - 2 * fi:.2f}" '
        f'rx="{jm.FIELD_RADIUS_MM}" ry="{jm.FIELD_RADIUS_MM}" fill="{config.paper_color}" />',
    ]

    if config.confetti:
        if mode == "title":
            jm.render_confetti(parts, x, y, side, card_offset_i + 13, ("#ffffff", "#ffffff", "#ffd23f"))
        else:
            jm.render_confetti(parts, x, y, side, card_offset_i + 97, ("#ffffff", "#ffd23f"))

    text_w = side - 2 * fi - 4.0
    if mode == "title":
        for part in jm.render_text_svg(
            cx, cy - 0.21 * side, track.artist.upper(), "artist", max_width_mm=text_w, max_chars_per_line=16,
            char_width_ratios=jm.OSWALD_SEMIBOLD_CHAR_WIDTH, font_size_mm=4.9, letter_spacing_mm=0.4,
            line3_shift_mm=4.0, line3_line_height_mm=3.8, line3_font_scale=0.75,
        ):
            parts.append(part)
        parts.append(
            f'<text x="{cx}" y="{cy + 0.105 * side:.2f}" text-anchor="middle" class="year">{track.year}</text>'
        )
        for part in jm.render_text_svg(
            cx, cy + 0.275 * side, track.title, "title", max_width_mm=text_w,
            char_width_ratios=jm.OSWALD_REGULAR_CHAR_WIDTH, font_size_mm=5.0,
        ):
            parts.append(part)
    else:
        parts.append(
            f'<text x="{cx}" y="{y + 4.0:.2f}" text-anchor="middle" '
            f'class="caption">{html.escape(config.qr_caption.upper())}</text>'
        )
        qr_path, qr_mm = track.qr_svg()
        qx = x + (side - qr_mm) / 2
        qy = y + (side - qr_mm) / 2 + 1.0
        parts.append(f'<g transform="translate({qx:.2f}, {qy:.2f})">')
        parts.append(qr_path)
        parts.append("</g>")

    parts.append("</svg>")

    with tempfile.NamedTemporaryFile(suffix=".svg", delete=False, mode="w", encoding="utf-8") as f:
        f.write("\n".join(parts))
        svg_path = f.name
    try:
        # SVG carries its own mm width/viewBox, so --dpi controls the output
        # pixel size directly; the bleed built into `full` already makes this
        # slightly larger than the slot so it overpaints neighbouring gaps
        # once pasted centered.
        subprocess.check_call(
            ["rsvg-convert", "--format=png", f"--dpi-x={DPI}", f"--dpi-y={DPI}", "-o", out_path, svg_path],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    finally:
        os.remove(svg_path)


def compose_sheet(
    template_img: Image.Image,
    slots_px: List[Tuple[int, int, int, int]],
    table,
    config,
    mode: str,
    card_offset: int,
    bleed_mm: float,
) -> Image.Image:
    cols = jm.CRICUT_COLS
    out = template_img.copy()

    with tempfile.TemporaryDirectory() as tmpdir:
        for i, track in enumerate(table.cells):
            col = i % cols
            row = i // cols
            if mode == "qr":
                col = (cols - 1) - col  # mirror for duplex (flip long edge)
            x0, y0, x1, y1 = slots_px[row * cols + col]

            if mode == "title":
                frame_color = config.accent_palette[(card_offset + i) % len(config.accent_palette)]
            else:
                frame_color = config.brand_color

            card_png = os.path.join(tmpdir, f"card_{i}.png")
            render_one_card_png(track, mode, frame_color, config, card_offset + i, bleed_mm, card_png)

            card_img = Image.open(card_png).convert("RGBA")
            # Card image covers (side + 2*bleed)mm; paste centered on the slot.
            # The card is a rounded rect on a transparent canvas, so its own
            # corners are transparent -- paste through the alpha channel, not
            # as opaque RGB, or those corners flatten to black and stamp over
            # the neighbouring card's rounded corner underneath.
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            paste_x = round(cx - card_img.width / 2)
            paste_y = round(cy - card_img.height / 2)
            out.paste(card_img, (paste_x, paste_y), card_img)

    return out


def load_template_image(template_pdf: fitz.Document) -> Image.Image:
    """
    Extract the template's single embedded print image, correctly flattened
    against white. Design Space exports this with a soft mask (has-mask) --
    extracting just the base image and ignoring the mask renders transparent
    areas as black instead of the intended white page background.
    """
    info = template_pdf[0].get_image_info(xrefs=True)[0]
    base_dict = template_pdf.extract_image(info["xref"])
    base = Image.open(io.BytesIO(base_dict["image"])).convert("RGB")
    smask_xref = base_dict.get("smask")
    if not smask_xref:
        return base
    mask = Image.open(io.BytesIO(template_pdf.extract_image(smask_xref)["image"])).convert("L")
    white_bg = Image.new("RGB", base.size, (255, 255, 255))
    return Image.composite(base, white_bg, mask)


def build_pdf_page(template_pdf: fitz.Document, image: Image.Image, out_doc: fitz.Document) -> None:
    page = template_pdf[0]
    info = page.get_image_info(xrefs=True)[0]
    bbox = fitz.Rect(info["bbox"])

    buf = io.BytesIO()
    image.save(buf, format="PNG")

    new_page = out_doc.new_page(width=page.rect.width, height=page.rect.height)
    new_page.insert_image(bbox, stream=buf.getvalue())


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python jeckster-generator/compose_ptc.py <template.pdf>")
        sys.exit(1)
    template_path = sys.argv[1]

    config = jm.Config.load("mkhitsgame.toml")
    track_cache = jm.load_track_cache()

    tracks = []
    for fname in os.listdir("tracks"):
        if not (fname.lower().endswith(".flac") or fname.lower().endswith(".mp3")):
            continue
        fname_full = os.path.join("tracks", fname)
        tracks.append(jm.Track.load(config, fname_full, track_cache))
    tracks.sort()

    capacity = jm.CRICUT_COLS * jm.CRICUT_ROWS
    tables = []
    table = jm.Table.new()
    for track in tracks:
        table.append(track)
        if len(table.cells) >= capacity:
            tables.append(table)
            table = jm.Table.new()
    if not table.is_empty():
        tables.append(table)

    template_pdf = fitz.open(template_path)
    template_img = load_template_image(template_pdf)
    slots_px = find_card_slots_px(template_img)
    print(f"Found {len(slots_px)} card slots in template ({jm.CRICUT_COLS}x{jm.CRICUT_ROWS} expected)")
    if len(slots_px) != capacity:
        print(f"ERROR: expected {capacity} slots, found {len(slots_px)}")
        sys.exit(1)

    # Bleed must not exceed half the template's own slot gap, or it overpaints
    # past the neighbouring card's true cut line, not just the scrap between
    # cut lines (this is what caused visible cross-contamination between
    # adjacent cards). Derive it from the template instead of assuming
    # CRICUT_BLEED_MM (1mm), which was sized for our own DIY layout's 2mm
    # gaps, not Design Space's much tighter auto-arrange spacing.
    cols, rows = jm.CRICUT_COLS, jm.CRICUT_ROWS
    col_gaps_px = [slots_px[c + 1][0] - slots_px[c][2] for c in range(cols - 1)]
    row_gaps_px = [slots_px[(r + 1) * cols][1] - slots_px[r * cols][3] for r in range(rows - 1)]
    min_gap_px = min(col_gaps_px + row_gaps_px)
    min_gap_mm = min_gap_px * MM_PER_PX
    bleed_mm = min_gap_mm * 0.35  # safety margin below the half-gap limit
    print(f"Template slot gap: {min_gap_mm:.2f}mm min -> using {bleed_mm:.2f}mm bleed")

    front_doc = fitz.open()
    back_doc = fitz.open()

    card_offset = 0
    for sheet_i, table in enumerate(tables):
        print(f"Sheet {sheet_i + 1}/{len(tables)}: {len(table.cells)} cards")
        front_img = compose_sheet(template_img, slots_px, table, config, "title", card_offset, bleed_mm)
        back_img = compose_sheet(template_img, slots_px, table, config, "qr", card_offset, bleed_mm)
        build_pdf_page(template_pdf, front_img, front_doc)
        build_pdf_page(template_pdf, back_img, back_doc)
        card_offset += len(table.cells)

    # insert_image() always stores raw pixels; compression only happens here.
    front_doc.save("build/ptc_front.pdf", deflate=True, deflate_images=True)
    back_doc.save("build/ptc_back.pdf", deflate=True, deflate_images=True)
    print(f"Wrote build/ptc_front.pdf and build/ptc_back.pdf ({len(tables)} pages each)")


if __name__ == "__main__":
    main()
