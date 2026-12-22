"""Two shots of one set-up: light the wide, keep the rig where it is, move only the camera, meter both.

    blender -b -t 4 --python-exit-code 1 --python examples/advanced/hero.py -- --out out/hero
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
import bpyrig  # noqa: E402
import build_light_rig  # noqa: E402
import meter_scene  # noqa: E402

SHOTS = {  # name: (camera position, point looked at, focal length in mm)
    "wide": ((0.0, -1.15, 0.36), (0.0, 0.0, 0.126), 70.0),
    "close": ((0.22, -0.66, 0.33), (-0.035, 0.0, 0.205), 85.0),
}


def aim_camera(position, target, lens):
    camera = bpy.context.scene.camera
    camera.location = position
    camera.rotation_euler = (Vector(target) - Vector(position)).to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = lens
    bpy.context.view_layer.update()


def main() -> None:
    parser = argparse.ArgumentParser(prog="hero.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=360)
    parser.add_argument("--samples", type=int, default=96)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    args.out.mkdir(parents=True, exist_ok=True)

    lit = args.out.resolve() / "hero.blend"
    build_light_rig.run(build_light_rig.parser().parse_args([
        "--demo", "--preset", str(HERE / "hero_rig.json"), "--width", str(args.width), "--height", str(args.height),
        "--plan-json", str(args.out / "plan.json"), "--save", str(lit)]))

    summary = []
    for index, (name, shot) in enumerate(SHOTS.items(), 1):
        aim_camera(*shot)  # the rig is not rebuilt: a new angle must not move the lights
        bpyrig.configure_render(args.width, args.height, args.samples)
        image = f"{index:02d}_{name}.png"
        bpyrig.render_still(args.out / image)
        summary.append({"label": f"{name}: same lights, camera moved", "image": image, "lights": 7})
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    bpy.ops.wm.open_mainfile(filepath=str(lit))
    reading = meter_scene.meter()
    (args.out / "meter.json").write_text(json.dumps(reading, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for row in reading["readings"]:
        stops = row["toward_source_stops"]
        print(f"meter {row['name']:<12}{'none' if stops is None else format(stops, '+.2f')}")
    print(f"meter key : fill {reading['ratios']['additive_ratio']:.2f}:1 (key+fill : fill)")



if __name__ == "__main__":
    main()
