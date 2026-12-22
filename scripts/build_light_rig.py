"""Apply a lighting rig preset to a scene, placed from the subject's size and the camera's direction.

    blender -b -t 4 scene.blend --python-exit-code 1 --python build_light_rig.py -- \
        --preset three_point --subject Bottle --key-fill-ratio 4 --save lit.blend
    blender -b -t 4 --python-exit-code 1 --python build_light_rig.py -- \
        --demo --preset product_softbox --render softbox.png

Presets: templates/rigs/ (python rigplan.py list). The rig goes into the CL_Rig
collection; running again replaces it. The world and view transform are replaced
too unless --keep-world or --keep-look is given. Tested with Blender 5.3.1.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpyrig  # noqa: E402
import demo_subject  # noqa: E402
import rigplan  # noqa: E402


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="build_light_rig.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--preset", required=True, help="bundled preset name or path to a preset JSON")
    p.add_argument("--subject", nargs="+", help="objects or collections to light (default: all renderable geometry)")
    p.add_argument("--camera", help="camera object the angles are measured from (default: scene camera)")
    p.add_argument("--demo", action="store_true", help="ignore the open file and build the test still life")
    p.add_argument("--key-stops", type=float, help="key level; 0 puts a white card facing the key at 1.0")
    p.add_argument("--key-fill-ratio", type=float, help="set the fill lights to this N:1 ratio")
    p.add_argument("--convention", choices=("additive", "source"), default="additive")
    p.add_argument("--hdri", type=Path, help="replace the preset's environment with this .hdr or .exr")
    p.add_argument("--hdri-rotation", type=float, default=0.0, help="degrees, counter-clockwise seen from above")
    p.add_argument("--hdri-key-azimuth", type=float,
                   help="rotate the HDRI so its brightest area sits at this rig azimuth (negative = camera left)")
    level = p.add_mutually_exclusive_group()
    level.add_argument("--hdri-strength", type=float, help="Background strength as given")
    level.add_argument("--hdri-stops", type=float, help="meter the HDRI: key level in stops vs unit exposure")
    p.add_argument("--no-backdrop", action="store_true", help="do not build the floor or sweep")
    p.add_argument("--keep-world", action="store_true", help="leave the existing world as it is")
    p.add_argument("--keep-look", action="store_true", help="leave view transform, exposure and white balance")
    p.add_argument("--hide-other-lights", action="store_true", help="hide lights that are not part of the rig")
    p.add_argument("--plan-json", type=Path, help="write the resolved plan here")
    p.add_argument("--save", type=Path, help="save the lit file to this .blend path")
    p.add_argument("--render", type=Path, help="render a preview still (.png, .jpg or .exr)")
    p.add_argument("--width", type=int, default=960)
    p.add_argument("--height", type=int, default=540)
    p.add_argument("--samples", type=int, default=64)
    return p


def run(args) -> dict:
    if args.demo:
        subject = demo_subject.build(args.width, args.height)
    else:
        subject = bpyrig.subject_objects(args.subject)
    preset = rigplan.load_preset(args.preset)
    if args.hdri:
        environment = {"type": "hdri", "file": str(args.hdri.resolve()), "rotation": args.hdri_rotation,
                       "camera_visible": False,
                       "backplate": preset.get("environment", {}).get("backplate", [0.05, 0.05, 0.05])}
        if args.hdri_strength is not None:
            environment["strength"] = args.hdri_strength
        else:
            environment["stops"] = args.hdri_stops if args.hdri_stops is not None else \
                (0.0 if not preset.get("lights") else -3.0)
        if args.hdri_key_azimuth is not None:
            environment["key_azimuth"] = args.hdri_key_azimuth
        preset["environment"] = environment
    bpy.context.view_layer.update()
    center, radius, lowest = bpyrig.bounds_of(subject)
    camera = bpyrig.camera_position(args.camera)
    plan = rigplan.resolve_rig(preset, center, radius, camera, lowest, args.key_stops, args.key_fill_ratio,
                               args.convention)
    hdr_dir = args.save.resolve().parent if args.save else None
    if hdr_dir:
        hdr_dir.mkdir(parents=True, exist_ok=True)
    others = [o for o in bpy.context.scene.objects if o.type == "LIGHT" and o not in bpyrig.rig_objects()]
    if args.hide_other_lights:
        for obj in others:
            obj.hide_render = obj.hide_viewport = True
    elif others:
        plan["warnings"].append(f"{len(others)} light(s) already in the scene still render: "
                                + ", ".join(o.name for o in others[:5]) + " (use --hide-other-lights)")
    created = bpyrig.apply_plan(plan, subject, backdrop=not args.no_backdrop, world=not args.keep_world,
                                look=not args.keep_look, hdr_dir=hdr_dir)
    print(rigplan.format_plan(plan))
    environment = created["environment"]
    if environment and environment.get("rotation_deg") is not None:
        print(f"world: strength {environment['strength']:.4f}, rotation {environment['rotation_deg']:.1f} deg")
    if args.plan_json:
        args.plan_json.parent.mkdir(parents=True, exist_ok=True)
        args.plan_json.write_text(rigplan.plan_to_json(plan) + "\n", encoding="utf-8")
    if args.save:
        bpy.ops.wm.save_as_mainfile(filepath=str(args.save.resolve()))
        print(f"saved {args.save.name}")
    if args.render:
        bpyrig.configure_render(args.width, args.height, args.samples)
        bpyrig.render_still(args.render)
        print(f"rendered {args.render.name}")
    return plan


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = parser().parse_args(argv)
    try:
        run(args)
    except (bpyrig.RigError, rigplan.PresetError, ValueError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
