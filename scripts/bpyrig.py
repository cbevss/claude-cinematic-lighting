"""Blender bindings for the cinematic-lighting skill: apply a resolved plan, link lights, set the world.

Imported by the command-line scripts in this folder; needs `bpy`. The maths and
validation live in lightcore.py, rigplan.py and make_environment.py, which run
without Blender. Tested in background mode with Blender 5.3.1.
"""
from __future__ import annotations

import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lightcore as lc  # noqa: E402
import make_environment as me  # noqa: E402

RIG_COLLECTION = "CL_Rig"
LINK_PREFIX = "CL_link_"
SUBJECT_KEY = "cl_subject"


class RigError(RuntimeError):
    """A problem with the scene or the request; the message says what to fix."""


# --------------------------------------------------------------------------- subject and camera

def rig_objects() -> set:
    collection = bpy.data.collections.get(RIG_COLLECTION)
    return set(collection.all_objects) if collection else set()


def subject_objects(names: list[str] | None = None) -> list:
    """Objects to be lit: the named objects or collections, or every renderable mesh outside the rig."""
    if names:
        found = []
        for name in names:
            if name in bpy.data.collections:
                found += [o for o in bpy.data.collections[name].all_objects if o.type != "LIGHT"]
            elif name in bpy.data.objects:
                obj = bpy.data.objects[name]
                found += [obj, *[c for c in obj.children_recursive if c.type != "LIGHT"]]
            else:
                raise RigError(f"no object or collection called {name!r}; check the names in the Outliner")
    else:
        rig = rig_objects()
        found = [o for o in bpy.context.scene.objects
                 if o.type in {"MESH", "CURVE", "FONT", "SURFACE", "META"} and not o.hide_render and o not in rig]
    if not found:
        raise RigError("nothing to light: the scene has no renderable geometry; pass --subject or --demo")
    return list(dict.fromkeys(found))


def remembered_subject() -> list[str] | None:
    """Names the rig was last built for, so later tools measure the same subject; None without a rig."""
    collection = bpy.data.collections.get(RIG_COLLECTION)
    names = json.loads(collection.get(SUBJECT_KEY, "[]")) if collection else []
    return [name for name in names if name in bpy.data.objects] or None


def bounds_of(objects) -> tuple[tuple[float, float, float], float, float]:
    """(centre, radius, lowest z) of the evaluated world-space bounding boxes."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    corners = []
    for obj in objects:
        evaluated = obj.evaluated_get(depsgraph)
        if evaluated.type == "EMPTY":
            continue
        corners += [tuple(evaluated.matrix_world @ Vector(corner)) for corner in evaluated.bound_box]
    if not corners:
        raise RigError("the subject has no geometry with a bounding box")
    center, radius = lc.bounding_sphere(corners)
    if radius <= 0:
        raise RigError("the subject has zero size")
    return center, radius, min(c[2] for c in corners)


def camera_position(name: str | None = None) -> tuple[float, float, float]:
    camera = bpy.data.objects.get(name) if name else bpy.context.scene.camera
    if camera is None or camera.type != "CAMERA":
        raise RigError("no camera: rigs are placed relative to the camera. Set a scene camera or pass --camera NAME")
    bpy.context.view_layer.update()
    return tuple(camera.matrix_world.translation)


# --------------------------------------------------------------------------- helpers

def _fresh_collection():
    old = bpy.data.collections.get(RIG_COLLECTION)
    if old:
        for obj in list(old.all_objects):
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and data.users == 0:
                (bpy.data.lights if isinstance(data, bpy.types.Light) else bpy.data.meshes).remove(data)
        bpy.data.collections.remove(old)
    for stale in [c for c in bpy.data.collections if c.name.startswith(LINK_PREFIX)]:
        bpy.data.collections.remove(stale)
    collection = bpy.data.collections.new(RIG_COLLECTION)
    bpy.context.scene.collection.children.link(collection)
    return collection


def _node_material(name: str):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.node_tree.nodes.clear()
    return material, material.node_tree, material.node_tree.nodes.new("ShaderNodeOutputMaterial")


def _surface(name: str, color, roughness: float):
    material, tree, output = _node_material(name)
    shader = tree.nodes.new("ShaderNodeBsdfPrincipled")
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Roughness"].default_value = roughness
    tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    return material


def _mesh_object(collection, name: str, vertices, faces, material=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in vertices], [], [tuple(f) for f in faces])
    mesh.update()
    if material:
        mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


# --------------------------------------------------------------------------- light and shadow linking

def _link_collection(name: str, included, excluded):
    collection = bpy.data.collections.new(name)
    for objects, state in ((included, "INCLUDE"), (excluded, "EXCLUDE")):
        for obj in objects:
            if obj.name in collection.objects:
                continue
            collection.objects.link(obj)
            index = list(collection.objects).index(obj)
            collection.collection_objects[index].light_linking.link_state = state
    return collection


def set_linking(emitter, receivers=(), exclude_receivers=(), blockers=(), exclude_blockers=()) -> None:
    """Light linking (which objects are lit) and shadow linking (which objects cast its shadows).

    Only includes: the light affects just those. Only excludes: everything but
    those. Both: the included minus the excluded. All four empty clears the
    links. Cycles supports this on lamps and emissive meshes.
    """
    for kind, included, excluded in (("receiver", receivers, exclude_receivers),
                                     ("blocker", blockers, exclude_blockers)):
        attribute = f"{kind}_collection"
        old = getattr(emitter.light_linking, attribute)
        collection = None
        if included or excluded:
            collection = _link_collection(f"{LINK_PREFIX}{emitter.name}_{kind}", included, excluded)
        setattr(emitter.light_linking, attribute, collection)
        if old and old.name.startswith(LINK_PREFIX) and old.users == 0:
            bpy.data.collections.remove(old)


def describe_linking(emitter) -> dict:
    out = {}
    for kind in ("receiver", "blocker"):
        collection = getattr(emitter.light_linking, f"{kind}_collection")
        if collection:
            out[kind] = {obj.name: entry.light_linking.link_state
                         for obj, entry in zip(collection.objects, collection.collection_objects)}
    return out


# --------------------------------------------------------------------------- lights

def _make_light(collection, entry: dict):
    data = bpy.data.lights.new(entry["name"], entry["type"])
    data.energy = entry["power"]
    data.exposure = 0.0
    data.color = entry["tint"]
    data.use_temperature = entry["kelvin"] is not None
    if entry["kelvin"] is not None:
        data.temperature = entry["kelvin"]
    data.use_shadow = entry["shadow"]
    if entry["type"] == "AREA":
        data.normalize = True
        data.shape = entry["shape"]
        data.size = entry["size_x"]
        if entry["shape"] in ("RECTANGLE", "ELLIPSE"):
            data.size_y = entry["size_y"]
        data.spread = math.radians(entry["spread_deg"])
    elif entry["type"] in ("POINT", "SPOT"):
        data.shadow_soft_size = entry["radius"]
        # With Soft Falloff off, Cycles 5.3.1 renders P/(4 pi d^2); with it on, P/(4 pi (d^2 + r^2)).
        data.use_soft_falloff = True
        if entry["type"] == "SPOT":
            data.spot_size = math.radians(entry["cone_deg"])
            data.spot_blend = entry["blend"]
    else:
        data.angle = math.radians(entry["sun_angle_deg"])
    obj = bpy.data.objects.new(entry["name"], data)
    collection.objects.link(obj)
    obj.location = entry["location"]
    obj.rotation_euler = entry["rotation_euler"]
    obj.visible_camera = False
    for key, value in entry["visible"].items():
        setattr(obj, f"visible_{key}", value)
    obj["cl_role"] = entry["role"]
    group = entry["group"].replace(" ", "_")
    layer = bpy.context.view_layer
    if group not in [g.name for g in layer.lightgroups]:
        layer.lightgroups.add(name=group)
    obj.lightgroup = group
    return obj


def _make_gobo(collection, entry: dict, light):
    gobo = entry["gobo"]
    material = _surface("CL_gobo_black", (0.0, 0.0, 0.0), 1.0)
    material.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.0
    obj = _mesh_object(collection, f"CL_gobo_{entry['name']}", gobo["vertices"], gobo["faces"], material)
    obj.location = gobo["location"]
    obj.rotation_euler = gobo["rotation_euler"]
    for name in ("camera", "diffuse", "glossy", "transmission", "volume_scatter"):
        setattr(obj, f"visible_{name}", False)
    obj["cl_role"] = "gobo"
    return obj


# --------------------------------------------------------------------------- environment

def _load_linear(path: Path, max_width: int = 256):
    """The image datablock plus a box-downsampled, top-row-first copy of its linear RGB for analysis."""
    import numpy as np  # bundled with Blender

    image = bpy.data.images.load(str(path), check_existing=True)
    width, height = image.size
    channels = image.channels
    buffer = np.empty(width * height * channels, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    rgb = buffer.reshape(height, width, channels)[::-1, :, :3]
    step = max(1, -(-width // max_width))
    rows, columns = height // step, width // step
    small = rgb[:rows * step, :columns * step].reshape(rows, step, columns, step, 3).mean(axis=(1, 3))
    return image, columns, rows, small.ravel().tolist()


def build_environment(environment: dict, camera_bearing_deg: float, hdr_dir: Path | None = None) -> dict:
    """Replace the scene world according to a plan's `environment`. Returns what was set."""
    kind = environment.get("type", "none")
    scene = bpy.context.scene
    if scene.world and not scene.world.name.startswith("CL_World"):
        scene.world.use_fake_user = True  # otherwise saving would drop the user's own world
    world = bpy.data.worlds.new("CL_World")
    scene.world = world
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputWorld")
    background = tree.nodes.new("ShaderNodeBackground")
    report = {"type": kind, "strength": 0.0, "rotation_deg": None}
    background.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    strength = 0.0

    if kind == "color":
        background.inputs["Color"].default_value = (*environment["color_linear"], 1.0)
        strength = environment["strength"]
    elif kind == "sky":
        sky = tree.nodes.new("ShaderNodeTexSky")
        sky.sky_type = "MULTIPLE_SCATTERING"
        sky.sun_disc = True
        sky.sun_intensity = 1.0
        sky.sun_elevation = math.radians(environment["sun_elevation"])
        # Measured in 5.3.1: rotation 0 puts the sun on +Y, and increasing it turns the sun towards +X.
        sky.sun_rotation = math.radians((90.0 - environment["sun_bearing_deg"]) % 360.0)
        tree.links.new(sky.outputs["Color"], background.inputs["Color"])
        strength = environment["strength"]
    elif kind in ("studio", "hdri"):
        if kind == "studio":
            spec = {"ambient": environment.get("ambient", {}), "emitters": environment["emitters"]}
            width, height, pixels = me.studio_environment(spec, 512)
            folder = Path(hdr_dir) if hdr_dir else Path(tempfile.mkdtemp(prefix="cl_env_"))
            path = folder / "cl_studio_environment.hdr"
            me.write_hdr(path, width, height, pixels)
            image = bpy.data.images.load(str(path), check_existing=False)
            image.pack()
            strength = environment["level"]
            rotation = environment["rotation_world_deg"]
        else:
            if not environment.get("file"):
                raise RigError("an hdri environment needs a file: pass --hdri path/to/image.hdr or .exr")
            path = Path(environment["file"])
            if not path.is_file():
                raise RigError(f"HDRI not found: {path}")
            image, width, height, pixels = _load_linear(path)
            info = me.analyse_environment(width, height, pixels)
            report["analysis"] = info
            if "level" in environment:
                strength = environment["level"] * info["strength_for_unit_exposure"]
            else:
                strength = environment["strength"]
            offset = float(environment.get("rotation", 0.0))
            if "key_azimuth" in environment:
                rotation = lc.rotation_for_key(camera_bearing_deg, environment["key_azimuth"],
                                               info["key_bearing_deg"]) + offset
            else:
                rotation = environment["rotation_world_deg"]
        coordinates = tree.nodes.new("ShaderNodeTexCoord")
        mapping = tree.nodes.new("ShaderNodeMapping")
        # A TEXTURE mapping applies the inverse transform, so a positive angle turns the environment
        # counter-clockwise seen from above, the same direction as rig azimuths.
        mapping.vector_type = "TEXTURE"
        mapping.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(rotation))
        texture = tree.nodes.new("ShaderNodeTexEnvironment")
        texture.image = image
        tree.links.new(coordinates.outputs["Generated"], mapping.inputs["Vector"])
        tree.links.new(mapping.outputs["Vector"], texture.inputs["Vector"])
        tree.links.new(texture.outputs["Color"], background.inputs["Color"])
        report["rotation_deg"] = rotation

    background.inputs["Strength"].default_value = strength
    report["strength"] = strength
    surface = background.outputs["Background"]
    if environment.get("camera_visible", True) is False and kind != "none":
        plate = tree.nodes.new("ShaderNodeBackground")
        plate.inputs["Color"].default_value = (*environment.get("backplate", [0.0, 0.0, 0.0]), 1.0)
        plate.inputs["Strength"].default_value = 1.0
        path_node = tree.nodes.new("ShaderNodeLightPath")
        mix = tree.nodes.new("ShaderNodeMixShader")
        tree.links.new(path_node.outputs["Is Camera Ray"], mix.inputs["Fac"])
        tree.links.new(surface, mix.inputs[1])
        tree.links.new(plate.outputs["Background"], mix.inputs[2])
        surface = mix.outputs["Shader"]
    tree.links.new(surface, output.inputs["Surface"])
    world.cycles_visibility.glossy = bool(environment.get("glossy_visible", True))
    return report


# --------------------------------------------------------------------------- whole plan

def _make_haze(collection, haze: dict):
    half = [value / 2.0 for value in haze["size"]]
    vertices = [(sx * half[0], sy * half[1], sz * half[2]) for sz in (-1, 1) for sy in (-1, 1) for sx in (-1, 1)]
    faces = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    material, tree, output = _node_material("CL_haze")
    volume = tree.nodes.new("ShaderNodeVolumePrincipled")
    volume.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    volume.inputs["Density"].default_value = haze["density"]
    volume.inputs["Anisotropy"].default_value = haze["anisotropy"]
    tree.links.new(volume.outputs["Volume"], output.inputs["Volume"])
    obj = _mesh_object(collection, "CL_haze", vertices, faces, material)
    obj.location = haze["center"]
    obj.rotation_euler = (0.0, 0.0, haze["rotation_z"])
    obj.display_type = "WIRE"
    obj["cl_role"] = "haze"
    return obj


def apply_look(look: dict) -> None:
    scene = bpy.context.scene
    view = scene.view_settings
    view.view_transform = look["view_transform"]
    view.look = look.get("look", "None")
    view.exposure = look.get("exposure", 0.0)
    view.gamma = 1.0
    view.use_curve_mapping = False
    if look.get("white_balance"):
        view.use_white_balance = True
        view.white_balance_temperature = look["white_balance"]
        view.white_balance_tint = look.get("white_balance_tint", 0.0)
    else:
        view.use_white_balance = False


def apply_plan(plan: dict, subject, *, backdrop: bool = True, world: bool = True, look: bool = True,
               hdr_dir: Path | None = None) -> dict:
    """Create the rig described by a resolved plan in the current scene, replacing an earlier CL_Rig."""
    collection = _fresh_collection()
    collection[SUBJECT_KEY] = json.dumps([obj.name for obj in subject])
    created = {"lights": [], "environment": None, "backdrop": None, "haze": None}
    tokens = {"subject": list(subject), "backdrop": []}

    if backdrop and plan["backdrop"].get("type", "none") != "none":
        spec = plan["backdrop"]
        sweep = _mesh_object(collection, "CL_backdrop", spec["vertices"], spec["faces"],
                             _surface("CL_backdrop", spec["color"], spec["roughness"]))
        for polygon in sweep.data.polygons:
            polygon.use_smooth = True
        sweep["cl_role"] = "backdrop"
        tokens["backdrop"] = [sweep]
        created["backdrop"] = sweep.name

    def resolve_tokens(names):
        objects = []
        for name in names or []:
            if name in tokens:
                objects += tokens[name]
            else:
                objects += subject_objects([name])
        return objects

    for entry in plan["lights"]:
        light = _make_light(collection, entry)
        if entry["gobo"]:
            _make_gobo(collection, entry, light)
        link = entry["link"]
        groups = {key: resolve_tokens(value) for key, value in link.items()}
        if link.get("receivers") and not groups["receivers"]:
            # Linked only to something that is not there (backdrop disabled): the light must not spill.
            light.hide_render = light.hide_viewport = True
        elif any(groups.values()):
            set_linking(light, **groups)
        created["lights"].append(light.name)

    if plan["haze"]:
        created["haze"] = _make_haze(collection, plan["haze"]).name
        bpy.context.scene.cycles.volume_bounces = 0
    if world:
        created["environment"] = build_environment(plan["environment"], plan["camera"]["bearing_deg"], hdr_dir)
    if look:
        apply_look(plan["look"])
    bpy.context.view_layer.update()
    return created


def configure_render(width: int, height: int, samples: int, seed: int = 1) -> None:
    """Cycles CPU settings for previews. Use blender-cycles-rendering for delivery settings."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.seed = seed
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 100


def render_still(path: Path) -> None:
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    formats = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".exr": "OPEN_EXR"}
    if path.suffix.lower() not in formats:
        raise RigError("render output must end in .png, .jpg or .exr")
    scene.render.image_settings.file_format = formats[path.suffix.lower()]
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
