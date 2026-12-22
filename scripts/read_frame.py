"""Read levels, clipping and edge separation from a rendered EXR, in scene-linear stops.

    blender -b -t 4 lit.blend --python-exit-code 1 --python read_frame.py -- frame.exr \
        --object Label --region edge 0.42 0.40 0.01 0.10 --region behind 0.38 0.40 0.02 0.10 \
        --pair edge behind --json frame.json

--region NAME X Y W H is a rectangle in fractions of the frame, measured from the
top left. --object NAME uses the projected bounding box of an object, so the
.blend that made the frame must be open and its camera unmoved. --pair A B
reports how many stops A sits over B. Render the EXR with build_light_rig.py
--render frame.exr; PNG and JPEG are refused because the view transform is baked in.

0 stops is scene-linear 1.0. View exposure is not in the EXR: add it by hand.
Exit code 1 when --max-clipped or --min-separation is given and not met.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpyrig  # noqa: E402
import lightcore as lc  # noqa: E402


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="read_frame.py", description=__doc__.split("\n\n")[0])
    p.add_argument("frame", type=Path, help="scene-linear .exr")
    p.add_argument("--region", nargs=5, action="append", default=[], metavar=("NAME", "X", "Y", "W", "H"),
                   help="rectangle in frame fractions from the top left; repeatable")
    p.add_argument("--object", nargs="+", default=[], help="objects read over their projected bounding box")
    p.add_argument("--pair", nargs=2, action="append", default=[], metavar=("A", "B"),
                   help="stops between two regions; repeatable")
    p.add_argument("--clip", type=float, default=16.0,
                   help="scene-linear value counted as clipped: 16 for AgX (default), 1 for Standard")
    p.add_argument("--max-clipped", type=float, help="fail if any region has more than this percentage clipped")
    p.add_argument("--min-separation", type=float, help="fail if any pair is closer than this many stops")
    p.add_argument("--json", type=Path, help="write the readings here")
    return p


def object_region(name: str) -> tuple[float, float, float, float]:
    """Projected bounding box of an object as (x, y, width, height), clamped to the frame."""
    scene = bpy.context.scene
    if scene.camera is None:
        raise bpyrig.RigError("--object needs the .blend that made the frame, with its camera")
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise bpyrig.RigError(f"no object called {name!r}")
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    points = [world_to_camera_view(scene, scene.camera, evaluated.matrix_world @ bpyrig.Vector(c))
              for c in evaluated.bound_box]
    if min(p.z for p in points) <= 0:
        raise bpyrig.RigError(f"{name!r} is partly behind the camera; use --region")
    x0, x1 = (min(1.0, max(0.0, f(p.x for p in points))) for f in (min, max))
    y0, y1 = (min(1.0, max(0.0, 1.0 - f(p.y for p in points))) for f in (max, min))
    if x1 <= x0 or y1 <= y0:
        raise bpyrig.RigError(f"{name!r} is outside the frame")
    return x0, y0, x1 - x0, y1 - y0


def load_luminance(path: Path) -> tuple[int, int, list[float]]:
    """Frame size and Rec.709 luminance, top row first."""
    import numpy as np  # bundled with Blender

    if path.suffix.lower() != ".exr":
        raise bpyrig.RigError("read_frame needs a scene-linear .exr; other formats have the view transform baked in")
    if not path.is_file():
        raise bpyrig.RigError(f"{path}: file not found")
    image = bpy.data.images.load(str(path.resolve()), check_existing=False)
    width, height = image.size
    if not width or not height:
        raise bpyrig.RigError(f"{path}: no readable pixels; save a single-layer EXR")
    buffer = np.empty(width * height * image.channels, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    rgb = buffer.reshape(height, width, image.channels)[::-1, :, :3]
    return width, height, (rgb @ np.array(lc.REC709_LUMA, dtype=np.float32)).ravel().tolist()


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = parser().parse_args(argv)
    try:
        width, height, luma = load_luminance(args.frame)
        boxes = {"frame": (0.0, 0.0, 1.0, 1.0)}
        for name, *numbers in args.region:
            boxes[name] = tuple(float(n) for n in numbers)
        for name in args.object:
            boxes[name] = object_region(name)
        regions = {name: lc.region_stats(luma, width, height, box, args.clip) for name, box in boxes.items()}
        pairs = []
        for a, b in args.pair:
            for name in (a, b):
                if name not in regions:
                    raise bpyrig.RigError(f"--pair names {name!r}, which is not a --region or --object")
            low = min(regions[a]["mean"], regions[b]["mean"])
            pairs.append({"a": a, "b": b, "stops": lc.factor_to_stops(regions[a]["mean"] / regions[b]["mean"])
                          if low > 0 else None})
    except (bpyrig.RigError, ValueError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2

    print(f"{'region':<16}{'mean':>10}{'stops':>8}{'peak':>10}{'clipped %':>11}")
    for name, r in regions.items():
        stops = "none" if r["mean_stops"] is None else f"{r['mean_stops']:+.2f}"
        print(f"{name:<16}{r['mean']:>10.4f}{stops:>8}{r['peak']:>10.3f}{r['clipped_percent']:>11.2f}")
    for pair in pairs:
        print(f"{pair['a']} over {pair['b']}: " + ("one side is black" if pair["stops"] is None
                                                   else f"{pair['stops']:+.2f} stops"))
    failures = []
    if args.max_clipped is not None:
        # The whole frame may hold designed highlights, so only the named regions are judged.
        failures += [f"{n}: {r['clipped_percent']:.2f}% clipped" for n, r in regions.items()
                     if n != "frame" and r["clipped_percent"] > args.max_clipped]
    if args.min_separation is not None:
        failures += [f"{p['a']} / {p['b']}: {abs(p['stops']):.2f} stops apart" for p in pairs
                     if p["stops"] is not None and abs(p["stops"]) < args.min_separation]
    for failure in failures:
        print(f"FAIL {failure}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"clip": args.clip, "regions": regions, "pairs": pairs, "failures": failures},
                                        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 1 if failures else 0


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
