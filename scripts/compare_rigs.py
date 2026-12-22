"""Render the same still life under several rigs or variants, for side-by-side comparison.

    blender -b -t 4 --python-exit-code 1 --python compare_rigs.py -- --out renders
    ... -- --out renders --variants examples/intermediate/ratio_ladder.json

Relative paths inside a variants file are read from the current directory.

Writes one PNG per variant and summary.json; contact_sheet.py turns that folder
into a labelled sheet. A variants file is a JSON list of objects with "label",
"preset" and optional "args" (build_light_rig.py options).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_light_rig  # noqa: E402
import rigplan  # noqa: E402


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="compare_rigs.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--out", type=Path, required=True, help="output folder")
    p.add_argument("--presets", nargs="+", help="preset names (default: every bundled preset)")
    p.add_argument("--variants", type=Path, help="JSON list of labelled variants instead of --presets")
    p.add_argument("--width", type=int, default=480)
    p.add_argument("--height", type=int, default=270)
    p.add_argument("--samples", type=int, default=64)
    return p


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = parser().parse_args(argv)
    if args.variants:
        variants = json.loads(args.variants.read_text(encoding="utf-8"))
    else:
        names = args.presets or [item["name"] for item in rigplan.list_presets()]
        variants = [{"label": rigplan.load_preset(n)["title"], "preset": n} for n in names]
    args.out.mkdir(parents=True, exist_ok=True)
    summary = []
    for index, variant in enumerate(variants, 1):
        slug = re.sub(r"[^a-z0-9]+", "_", variant["label"].lower()).strip("_")
        image = args.out / f"{index:02d}_{slug}.png"
        options = ["--demo", "--preset", variant["preset"], "--render", str(image), "--width", str(args.width),
                   "--height", str(args.height), "--samples", str(args.samples), *variant.get("args", [])]
        plan = build_light_rig.run(build_light_rig.parser().parse_args(options))
        ratios = plan["ratios"] or {}
        summary.append({"label": variant["label"], "preset": variant["preset"], "image": image.name,
                        "lights": len(plan["lights"]), "additive_ratio": ratios.get("additive_ratio")})
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(summary)} renders and summary.json")
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
