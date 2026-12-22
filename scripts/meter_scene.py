"""Incident-light meter for a Blender scene: read every light separately at the subject, in stops.

    blender -b -t 4 lit.blend --python-exit-code 1 --python meter_scene.py -- --json meter.json
    ... -- --subject Bottle --at 0 0 0.15

A small white diffuse card is put at the metering point (default: centre of the
subject the rig was built for), and each light is rendered alone, with scene geometry hidden so that
nothing blocks the reading (gobos and haze stay). Two readings per source:

  toward source   card facing the light: what an incident meter pointed at it reads
  toward camera   card facing the camera: what that light contributes to a front surface

The world is read on six axes; opposite readings give its dominant direction
exactly, and "toward source" is the card facing it. That direction is printed
as a rig azimuth and elevation, with key side : shadow side for scenes lit by
the world alone.

Light linking is respected: a light linked only to a backdrop reads as nothing,
one linked to part of the subject is read at the metering point.
Values are scene-linear; 0 stops means a white card renders at 1.0 before
exposure and view transform. The file is not modified on disk.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpyrig  # noqa: E402
import lightcore as lc  # noqa: E402

KEEP_ROLES = ("gobo", "haze")


def _card(size: float):
    half = size / 2.0
    mesh = bpy.data.meshes.new("CL_meter_card")
    mesh.from_pydata([(-half, -half, 0), (half, -half, 0), (half, half, 0), (-half, half, 0)], [], [(0, 1, 2, 3)])
    material = bpy.data.materials.new("CL_meter_white")
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    shader = tree.nodes.new("ShaderNodeBsdfDiffuse")
    shader.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    mesh.materials.append(material)
    obj = bpy.data.objects.new("CL_meter_card", mesh)
    bpy.context.scene.collection.objects.link(obj)
    for name in ("diffuse", "glossy", "transmission", "volume_scatter", "shadow"):
        setattr(obj, f"visible_{name}", False)
    return obj


def _read(card, camera, point: Vector, normal: Vector, size: float, folder: Path) -> list[float]:
    rotation = normal.to_track_quat("Z", "Y").to_euler()
    card.location, card.rotation_euler = point, rotation
    camera.location, camera.rotation_euler = point + normal * size, rotation
    bpy.context.view_layer.update()
    path = folder / "reading.exr"
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(str(path))
    pixels = list(image.pixels)
    channels = image.channels
    bpy.data.images.remove(image)
    count = len(pixels) // channels
    return [sum(pixels[i * channels + c] for i in range(count)) / count for c in range(3)]


def _read_world(card, camera, point: Vector, toward_camera: Vector, size: float, folder: Path):
    """The world's reading on a card facing its dominant direction, and where that is relative to the camera."""
    axes = [Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))]
    along, against = ([lc.luminance(_read(card, camera, point, axis * sign, size, folder)) for axis in axes]
                      for sign in (1, -1))
    direction, _ = lc.dominant_direction(along, against)
    if direction is None:  # even light: every card reads the same
        return _read(card, camera, point, toward_camera, size, folder), {}
    facing = Vector(direction)
    at_source = _read(card, camera, point, facing, size, folder)
    opposite = lc.luminance(_read(card, camera, point, -facing, size, folder))
    azimuth = math.degrees(math.atan2(facing.y, facing.x) - math.atan2(toward_camera.y, toward_camera.x))
    return at_source, {
        "azimuth_deg": (azimuth + 180.0) % 360.0 - 180.0, "elevation_deg": math.degrees(math.asin(facing.z)),
        "key_side_to_shadow_side": lc.luminance(at_source) / opposite if opposite > 1e-9 else None}


def _stops(value: float):
    return math.log2(value) if value > 1e-9 else None


def _include_card(light, subject) -> None:
    """A light linked to include part of the subject must also reach the card, so drop its receiver list.

    Lights linked to other things only (a backdrop light) stay linked and read as
    nothing; exclude-only lists light the card anyway.
    """
    linked = bpyrig.describe_linking(light).get("receiver", {})
    if any(linked.get(obj.name) == "INCLUDE" for obj in subject):
        light.light_linking.receiver_collection = None


def meter(subject_names=None, at=None, samples: int = 256) -> dict:
    scene = bpy.context.scene
    subject = bpyrig.subject_objects(subject_names or bpyrig.remembered_subject())
    center, radius, _ = bpyrig.bounds_of(subject)
    point = Vector(at if at else center)
    toward_camera = (Vector(bpyrig.camera_position()) - point).normalized()
    size = radius * 0.02

    lights = [o for o in scene.objects if o.type == "LIGHT" and not o.hide_render]
    world = scene.world
    for obj in scene.objects:
        if obj.type != "LIGHT" and obj.get("cl_role") not in KEEP_ROLES:
            obj.hide_render = True
    for light in lights:
        _include_card(light, subject)
    card = _card(size)
    data = bpy.data.cameras.new("CL_meter_camera")
    data.type, data.ortho_scale = "ORTHO", size * 0.5
    data.clip_start = size * 0.01
    camera = bpy.data.objects.new("CL_meter_camera", data)
    scene.collection.objects.link(camera)
    scene.camera = camera

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.sample_clamp_direct = 0.0
    scene.cycles.sample_clamp_indirect = 0.0
    scene.cycles.volume_bounces = 0
    scene.render.use_compositing = False
    scene.render.use_sequencer = False
    scene.render.resolution_x = scene.render.resolution_y = 16
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.use_border = False
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_depth = "32"

    readings = []
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        sources = [(light.name, light) for light in sorted(lights, key=lambda o: o.name)]
        if world:
            sources.append(("(world)", None))
        for name, light in sources:
            for other in lights:
                other.hide_render = other is not light
            scene.world = world if light is None else None
            if light is None:
                direction = toward_camera
            elif light.data.type == "SUN":
                direction = (light.matrix_world.to_quaternion() @ Vector((0, 0, 1))).normalized()
            else:
                direction = (light.matrix_world.translation - point).normalized()
            front = _read(card, camera, point, toward_camera, size, folder)
            extra = {}
            if light is None:
                at_source, extra = _read_world(card, camera, point, toward_camera, size, folder)
            else:
                at_source = _read(card, camera, point, direction, size, folder)
            readings.append({**extra,
                "name": name, "role": (light.get("cl_role") if light else "environment"),
                "toward_source": lc.luminance(at_source), "toward_source_stops": _stops(lc.luminance(at_source)),
                "toward_camera": lc.luminance(front), "toward_camera_stops": _stops(lc.luminance(front)),
                "rgb_toward_source": at_source,
            })
    total = sum(r["toward_camera"] for r in readings)
    key = sum(r["toward_source"] for r in readings if r["role"] == "key")
    fill = sum(r["toward_source"] for r in readings if r["role"] in ("fill", "bounce"))
    ratios = lc.ratio_report(key, fill) if key > 1e-9 and fill > 1e-9 else None
    return {"point": list(point), "readings": readings, "total_toward_camera": total,
            "total_toward_camera_stops": _stops(total), "ratios": ratios}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="meter_scene.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--subject", nargs="+", help="objects or collections whose centre is metered")
    p.add_argument("--at", nargs=3, type=float, metavar=("X", "Y", "Z"), help="metering point in world metres")
    p.add_argument("--samples", type=int, default=256)
    p.add_argument("--json", type=Path, help="write the readings here")
    return p


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = parser().parse_args(argv)
    try:
        result = meter(args.subject, args.at, args.samples)
    except bpyrig.RigError as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2

    def fmt(value):
        return f"{value:+.2f}" if value is not None else "none"

    print(f"{'source':<16}{'role':<13}{'toward source':>15}{'toward camera':>15}   (stops)")
    for r in result["readings"]:
        print(f"{r['name']:<16}{str(r['role']):<13}{fmt(r['toward_source_stops']):>15}{fmt(r['toward_camera_stops']):>15}")
        if "azimuth_deg" in r:
            sides = r["key_side_to_shadow_side"]
            print(f"  from azimuth {r['azimuth_deg']:+.0f}, elevation {r['elevation_deg']:+.0f} deg"
                  + (f"; key side : shadow side = {sides:.1f}:1" if sides else ""))
    print(f"total toward camera {fmt(result['total_toward_camera_stops'])} stops")
    if result["ratios"]:
        print(f"key : fill = {result['ratios']['source_ratio']:.2f}:1 (source), "
              f"{result['ratios']['additive_ratio']:.2f}:1 (key+fill : fill)")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
