#!/usr/bin/env python3
"""Lay out the renders from compare_rigs.py as one labelled sheet. Needs Pillow.

    python contact_sheet.py renders --out sheet.jpg --columns 3
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def label_for(entry: dict) -> str:
    ratio = entry.get("additive_ratio")
    count = entry.get("lights", 0)
    detail = f"{count} light{'s' if count != 1 else ''}" if count else "environment only"
    if ratio:
        detail += f", {ratio:.1f}:1"
    return f"{entry['label']}  ({detail})"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", type=Path, help="folder holding summary.json")
    parser.add_argument("--out", type=Path, required=True, help=".jpg or .png output")
    parser.add_argument("--columns", type=int, default=3)
    parser.add_argument("--width", type=int, default=960, help="sheet width in pixels")
    parser.add_argument("--plain-labels", action="store_true", help="label with the variant name only")
    args = parser.parse_args(argv)
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("error: Pillow is required: python -m pip install pillow", file=sys.stderr)
        return 2
    index = args.folder / "summary.json"
    if not index.is_file():
        print(f"error: {index} not found; run compare_rigs.py first", file=sys.stderr)
        return 2
    entries = json.loads(index.read_text(encoding="utf-8"))
    if not entries or args.columns < 1:
        print("error: nothing to lay out", file=sys.stderr)
        return 2
    images = [Image.open(args.folder / e["image"]).convert("RGB") for e in entries]
    cell = args.width // args.columns
    tile = round(images[0].height * cell / images[0].width)
    band = 22
    rows = (len(images) + args.columns - 1) // args.columns
    sheet = Image.new("RGB", (cell * args.columns, rows * (tile + band)), (18, 18, 20))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=13)
    for i, (entry, image) in enumerate(zip(entries, images)):
        x, y = (i % args.columns) * cell, (i // args.columns) * (tile + band)
        sheet.paste(image.resize((cell, tile), Image.LANCZOS), (x, y))
        text = entry["label"] if args.plain_labels else label_for(entry)
        draw.text((x + 6, y + tile + 4), text, font=font, fill=(225, 225, 228))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    options = {"quality": 90} if args.out.suffix.lower() in (".jpg", ".jpeg") else {"optimize": True}
    sheet.save(args.out, **options)
    print(f"wrote {args.out} ({sheet.width}x{sheet.height})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
