"""Light linking and shadow linking for lights already in a .blend file.

    blender -b -t 4 scene.blend --python-exit-code 1 --python light_link.py -- --list
    blender -b -t 4 scene.blend --python-exit-code 1 --python light_link.py -- \
        --light Rim --only Hero --save linked.blend
    ... -- --light Fill --exclude Backdrop        light everything except the backdrop
    ... -- --light Key --no-shadow-from Gobo      the object stops blocking this light
    ... -- --light Rim --clear

Names may be objects or collections. --only and --exclude control which objects
receive the light; --shadow-only and --no-shadow-from control which objects cast
its shadows. Cycles supports linking on lamps and emissive meshes.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpyrig  # noqa: E402


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="light_link.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--light", nargs="+", default=[], help="emitters to change")
    p.add_argument("--only", nargs="+", default=[], help="light only these")
    p.add_argument("--exclude", nargs="+", default=[], help="light everything but these")
    p.add_argument("--shadow-only", nargs="+", default=[], help="only these cast shadows from the light")
    p.add_argument("--no-shadow-from", nargs="+", default=[], help="these cast no shadow from the light")
    p.add_argument("--clear", action="store_true", help="remove all linking from the lights")
    p.add_argument("--list", action="store_true", help="print the linking of every emitter as JSON")
    p.add_argument("--save", type=Path, help="write the result to this .blend path")
    return p


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = parser().parse_args(argv)
    changes = any((args.only, args.exclude, args.shadow_only, args.no_shadow_from, args.clear))
    try:
        if changes and not args.light:
            raise bpyrig.RigError("say which emitters to change with --light")
        if changes:
            groups = {"receivers": args.only, "exclude_receivers": args.exclude,
                      "blockers": args.shadow_only, "exclude_blockers": args.no_shadow_from}
            found = {key: (bpyrig.subject_objects(value) if value else []) for key, value in groups.items()}
            for name in args.light:
                emitter = bpy.data.objects.get(name)
                if emitter is None:
                    raise bpyrig.RigError(f"no object called {name!r}")
                bpyrig.set_linking(emitter, **({} if args.clear else found))
                print(f"{name}: {json.dumps(bpyrig.describe_linking(emitter))}")
        if args.list:
            print(json.dumps({o.name: bpyrig.describe_linking(o) for o in bpy.context.scene.objects
                              if o.type == "LIGHT" or bpyrig.describe_linking(o)}, indent=2, sort_keys=True))
        if args.save:
            bpy.ops.wm.save_as_mainfile(filepath=str(args.save.resolve()))
            print(f"saved {args.save.name}")
    except bpyrig.RigError as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
