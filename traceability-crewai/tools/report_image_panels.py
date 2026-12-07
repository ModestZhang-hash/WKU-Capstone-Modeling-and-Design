"""Non-destructive, source-sized image panels for the Design report.

UI cuts use actual glyph-free scanlines and protect complete input, action and
feedback boxes. Adjacent panels repeat a small strip of context. Source model
details are explicitly labelled spatial crops; the original overview is retained
by the caller. No semantic content or source pixels are redrawn.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter


def _glyph_rows(image: Image.Image) -> list[bool]:
    red, green, blue = image.convert("RGB").split()
    maximum = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    mask = maximum.point(lambda value: 255 if value < 156 else 0).filter(ImageFilter.MaxFilter(3))
    return [mask.crop((0, y, image.width, y + 1)).getbbox() is not None for y in range(image.height)]


def _control_bands(image: Image.Image) -> list[tuple[int, int]]:
    """Pair the native wireframe's horizontal outlines, ignoring card borders."""
    rgb = image.convert("RGB")
    pixels = rgb.load()
    scale = image.width / 1440
    expected_left, expected_right = 55 * scale, 905 * scale
    limit_x = min(image.width, round(950 * scale))
    colors = ((124, 144, 170), (101, 131, 173), (188, 200, 215))
    bands = []
    for color in colors:
        lines = []
        for y in range(image.height):
            matches = [x for x in range(limit_x) if all(abs(pixels[x, y][channel] - color[channel]) <= 2 for channel in range(3))]
            # A card's vertical edge can share the feedback outline color.
            # Inspect the longest horizontal run instead of its first pixel.
            run, longest = [], []
            for x in matches if len(matches) >= 550 * scale else []:
                if run and x != run[-1] + 1:
                    if len(run) > len(longest):
                        longest = run
                    run = []
                run.append(x)
            if len(run) > len(longest):
                longest = run
            if len(longest) >= 550 * scale and abs(longest[0] - expected_left) <= 11 * scale and abs(longest[-1] - expected_right) <= 11 * scale:
                if lines and y <= lines[-1][1] + 1:
                    lines[-1] = (lines[-1][0], y)
                else:
                    lines.append((y, y))
        index = 0
        while index + 1 < len(lines):
            top, bottom = lines[index][0], lines[index + 1][1]
            if 30 * scale <= bottom - top <= 220 * scale:
                # Text-input labels sit immediately before their controls.
                label_allowance = 46 * scale if color == colors[0] else 3 * scale
                bands.append((max(0, round(top - label_allowance)), min(image.height - 1, round(bottom + 3 * scale))))
                index += 2
            else:
                index += 1
    return bands


def plan_panels(path: str | Path, max_height_px: int, output_dir: str | Path) -> list[Path]:
    """Return source-width PNG crops with safe, balanced, overlapping boundaries."""
    source = Path(path).absolute()
    output = Path(output_dir).absolute()
    if max_height_px < 300:
        raise ValueError("UI panel height must leave room for complete field controls")
    with Image.open(source) as opened:
        image = opened.convert("RGB")
    output.mkdir(parents=True, exist_ok=True)
    if image.height <= max_height_px:
        target = output / f"{source.stem}-panel-1.png"
        image.save(target)
        return [target]
    glyphs = _glyph_rows(image)
    bands = _control_bands(image)
    safe = [not occupied for occupied in glyphs]
    for top, bottom in bands:
        for y in range(top, bottom + 1):
            safe[y] = False
    count = math.ceil((image.height - 36) / (max_height_px - 36))
    selected = None
    # The final crop is balanced with the others rather than becoming a tail.
    for number in range(count, count + 5):
        previous_start = 0
        boundaries = []
        possible = True
        for index in range(1, number):
            ideal = image.height * index / number
            candidates = []
            for end in range(max(1, round(ideal) - 80), min(image.height - 1, round(ideal) + 81)):
                if not safe[end] or end - previous_start > max_height_px:
                    continue
                for overlap in range(28, 121):
                    start = end - overlap
                    if start > previous_start and safe[start]:
                        score = abs((start + end) / 2 - ideal) + abs(overlap - 36) / 10 + max(0, overlap - 40) / 2
                        candidates.append((score, start, end))
            if not candidates:
                possible = False
                break
            _, start, end = min(candidates)
            boundaries.append((start, end))
            previous_start = start
        if possible and image.height - previous_start <= max_height_px:
            selected = boundaries
            break
    if selected is None:
        raise ValueError("No glyph-free control-safe balanced UI panel plan fits the requested height")
    crops = []
    boxes = []
    start = 0
    for _, end in selected:
        boxes.append((0, start, image.width, end))
        start = selected[len(boxes) - 1][0]
    boxes.append((0, start, image.width, image.height))
    for index, box in enumerate(boxes, 1):
        target = output / f"{source.stem}-panel-{index}.png"
        image.crop(box).save(target)
        crops.append(target)
    (output / f"{source.stem}-panel-plan.json").write_text(json.dumps({
        "source": str(source), "source_size": list(image.size), "boxes": boxes,
        "protected_controls": bands, "max_height_px": max_height_px,
        "overlap_px": [end - begin for begin, end in selected],
        "boundary_rule": "No dark glyph at either boundary; complete control bands protected; prefer 28-40 px overlap, enlarge to repeat a complete control when necessary",
    }, indent=2) + "\n", encoding="utf-8")
    return crops


def _starts(length: int, span: int, overlap: int) -> list[int]:
    if length <= span:
        return [0]
    count = math.ceil((length - overlap) / (span - overlap))
    return [round(index * (length - span) / (count - 1)) for index in range(count)]


def source_diagram_detail_panels(path: str | Path, output_dir: str | Path, *, tile_width: int = 900,
                                tile_height: int = 550, overlap: int = 60) -> list[dict]:
    """Return labelled full-resolution regional details, keeping their exact pixels.

    Regions are not a replacement or redraw of the source overview. The caller
    captions row/column and pixel bounds so cut relationships remain locatable.
    """
    if overlap < 0 or min(tile_width, tile_height) <= overlap:
        raise ValueError("Tile dimensions must exceed the nonnegative overlap")
    source, output = Path(path).absolute(), Path(output_dir).absolute()
    with Image.open(source) as opened:
        image = opened.convert("RGB")
    output.mkdir(parents=True, exist_ok=True)
    result = []
    for row, y in enumerate(_starts(image.height, tile_height, overlap), 1):
        for column, x in enumerate(_starts(image.width, tile_width, overlap), 1):
            box = (x, y, min(image.width, x + tile_width), min(image.height, y + tile_height))
            crop = image.crop(box)
            target = output / f"{source.stem}-detail-r{row}-c{column}.png"
            crop.save(target)
            result.append({"path": target, "row": row, "column": column, "box_px": box,
                           "width": crop.width, "height": crop.height,
                           "label": f"Source detail row {row} column {column}; x {box[0]}-{box[2]}, y {box[1]}-{box[3]} px"})
    return result
