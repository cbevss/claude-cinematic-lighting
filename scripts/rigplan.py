#!/usr/bin/env python3
"""Validate lighting rig presets and resolve them into concrete light placements. No bpy.

A preset (templates/rigs/*.json) describes a rig relative to the subject:
angles around the camera axis, distances and sizes in subject radii, levels in
stops relative to the key. Resolving it against a real subject (centre, radius,
camera position) produces a plan in metres and Blender watts that
scripts/build_light_rig.py applies inside Blender and that can be inspected or
tested without Blender.

    python rigplan.py list
    python rigplan.py validate ../templates/rigs/three_point.json
    python rigplan.py resolve --preset three_point --subject-radius 0.4 \
        --subject-center 0 0 0.4 --camera 0 -3 0.9 --key-fill-ratio 4 --json plan.json
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lightcore as lc  # noqa: E402

PRESET_SCHEMA = "cinematic-lighting/rig/1"
PLAN_SCHEMA = "cinematic-lighting/plan/1"
ROLES = ("key", "fill", "rim", "kicker", "back", "hair", "background", "overhead", "strip", "accent",
         "bounce", "practical", "shaft")
FILL_ROLES = ("fill", "bounce")
VISIBILITY_KEYS = ("diffuse", "glossy", "transmission", "volume_scatter")
ENVIRONMENT_TYPES = ("none", "color", "hdri", "sky", "studio")
BACKDROP_TYPES = ("none", "floor", "sweep")
VIEW_TRANSFORMS = ("Standard", "Khronos PBR Neutral", "AgX", "Filmic", "ACES 1.3", "ACES 2.0")
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates" / "rigs"
SUN_ANGULAR_DIAMETER_DEG = 0.526
GOBO_PATTERNS = ("slats", "grid")


class PresetError(ValueError):
    """Raised when a preset or a resolve request is invalid. The message lists every problem found."""


# --------------------------------------------------------------------------- validation

def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _vec(value, length: int) -> bool:
    return isinstance(value, list) and len(value) == length and all(_is_number(v) for v in value)


def _check_tokens(value, where: str, problems: list[str]) -> None:
    if value is None:
        return
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        problems.append(f"{where} must be a list of names ('subject', 'backdrop' or object/collection names)")


def validate_preset(preset: dict) -> list[str]:
    """Return a list of problems; an empty list means the preset is valid."""
    problems: list[str] = []
    if not isinstance(preset, dict):
        return ["preset must be a JSON object"]
    if preset.get("schema") != PRESET_SCHEMA:
        problems.append(f"schema must be {PRESET_SCHEMA!r}")
    for field in ("name", "title", "description"):
        if not isinstance(preset.get(field), str) or not preset.get(field).strip():
            problems.append(f"{field} must be a non-empty string")
    if "key_stops" in preset and not _is_number(preset["key_stops"]):
        problems.append("key_stops must be a number")

    lights = preset.get("lights", [])
    if not isinstance(lights, list):
        problems.append("lights must be a list")
        lights = []
    names: set[str] = set()
    keys = 0
    for index, light in enumerate(lights):
        where = f"lights[{index}]"
        if not isinstance(light, dict):
            problems.append(f"{where} must be an object")
            continue
        name = light.get("name")
        if not isinstance(name, str) or not name:
            problems.append(f"{where}.name must be a non-empty string")
        elif name in names:
            problems.append(f"{where}.name {name!r} is used twice")
        else:
            names.add(name)
            where = f"light {name!r}"
        role = light.get("role")
        if role not in ROLES:
            problems.append(f"{where}: role must be one of {', '.join(ROLES)}")
        keys += role == "key"
        kind = light.get("type")
        if kind not in lc.LIGHT_TYPES:
            problems.append(f"{where}: type must be one of {', '.join(lc.LIGHT_TYPES)}")
        for field, low, high in (("azimuth", -360.0, 360.0), ("elevation", -90.0, 90.0)):
            if not _is_number(light.get(field)) or not low <= light[field] <= high:
                problems.append(f"{where}: {field} must be a number in [{low:g}, {high:g}] degrees")
        if kind != "SUN" and (not _is_number(light.get("distance")) or light["distance"] <= 0):
            problems.append(f"{where}: distance must be a positive number of subject radii")
        if "stops" in light and not _is_number(light["stops"]):
            problems.append(f"{where}: stops must be a number")
        if role == "key" and light.get("stops", 0.0) != 0.0:
            problems.append(f"{where}: the key is the reference and must have stops 0 (use key_stops to move the rig)")
        if role != "key" and "stops" not in light:
            problems.append(f"{where}: stops (level relative to the key) is required")
        if "kelvin" in light and (not _is_number(light["kelvin"]) or not 1000 <= light["kelvin"] <= 20000):
            problems.append(f"{where}: kelvin must be between 1000 and 20000")
        if "tint" in light and (not _vec(light["tint"], 3) or min(light["tint"]) < 0):
            problems.append(f"{where}: tint must be three non-negative numbers")
        if "aim" in light and not _vec(light["aim"], 3):
            problems.append(f"{where}: aim must be [right, away, up] in subject radii")
        if "roll" in light and not _is_number(light["roll"]):
            problems.append(f"{where}: roll must be a number of degrees")
        if kind == "AREA":
            shape = light.get("shape", "SQUARE")
            size = light.get("size")
            if shape not in lc.AREA_SHAPES:
                problems.append(f"{where}: shape must be one of {', '.join(lc.AREA_SHAPES)}")
            elif shape in ("SQUARE", "DISK"):
                if not _is_number(size) or size <= 0:
                    problems.append(f"{where}: size must be one positive number for a {shape} light")
            elif not _vec(size, 2) or min(size) <= 0:
                problems.append(f"{where}: size must be [x, y] positive numbers for a {shape} light")
            if "spread" in light and (not _is_number(light["spread"]) or not 1 <= light["spread"] <= 180):
                problems.append(f"{where}: spread must be between 1 and 180 degrees")
        elif kind in ("POINT", "SPOT"):
            if "radius" in light and (not _is_number(light["radius"]) or light["radius"] < 0):
                problems.append(f"{where}: radius must be a non-negative number of subject radii")
            if kind == "SPOT":
                if not _is_number(light.get("cone")) or not 1 <= light["cone"] <= 180:
                    problems.append(f"{where}: cone must be between 1 and 180 degrees")
                if "blend" in light and (not _is_number(light["blend"]) or not 0 <= light["blend"] <= 1):
                    problems.append(f"{where}: blend must be between 0 and 1")
        elif kind == "SUN":
            if "angle" in light and (not _is_number(light["angle"]) or not 0 <= light["angle"] <= 180):
                problems.append(f"{where}: angle must be between 0 and 180 degrees")
        visible = light.get("visible", {})
        if not isinstance(visible, dict) or any(k not in VISIBILITY_KEYS or not isinstance(v, bool)
                                                 for k, v in visible.items()):
            problems.append(f"{where}: visible may only set {', '.join(VISIBILITY_KEYS)} to true or false")
        if "shadow" in light and not isinstance(light["shadow"], bool):
            problems.append(f"{where}: shadow must be true or false")
        link = light.get("link", {})
        if not isinstance(link, dict) or set(link) - {"receivers", "exclude_receivers", "blockers", "exclude_blockers"}:
            problems.append(f"{where}: link may contain receivers, exclude_receivers, blockers, exclude_blockers")
        else:
            for field, value in link.items():
                _check_tokens(value, f"{where}: link.{field}", problems)
        if "group" in light and (not isinstance(light["group"], str) or not light["group"]):
            problems.append(f"{where}: group must be a non-empty string")
        gobo = light.get("gobo")
        if gobo is not None:
            if not isinstance(gobo, dict) or gobo.get("pattern") not in GOBO_PATTERNS:
                problems.append(f"{where}: gobo.pattern must be one of {', '.join(GOBO_PATTERNS)}")
            else:
                count = gobo.get("count", 6)
                if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 32:
                    problems.append(f"{where}: gobo.count must be a whole number from 1 to 32")
                if not _is_number(gobo.get("open", 0.5)) or not 0.05 <= gobo.get("open", 0.5) <= 0.95:
                    problems.append(f"{where}: gobo.open must be between 0.05 and 0.95")
                for field in ("distance", "size"):
                    if not _is_number(gobo.get(field)) or gobo[field] <= 0:
                        problems.append(f"{where}: gobo.{field} must be a positive number of subject radii")
                if kind != "SUN" and _is_number(gobo.get("distance")) and _is_number(light.get("distance")) \
                        and gobo["distance"] >= light["distance"]:
                    problems.append(f"{where}: gobo.distance must be less than the light's distance")

    environment = preset.get("environment", {"type": "none"})
    if not isinstance(environment, dict) or environment.get("type") not in ENVIRONMENT_TYPES:
        problems.append(f"environment.type must be one of {', '.join(ENVIRONMENT_TYPES)}")
        environment = {"type": "none"}
    kind = environment.get("type")
    if lights and keys != 1:
        problems.append(f"exactly one light must have role 'key' (found {keys})")
    if not lights and kind == "none":
        problems.append("a preset needs at least one light or an environment")
    if kind in ("color", "sky", "studio") and not _is_number(environment.get("stops")):
        problems.append("environment.stops (level relative to the key) is required for color, sky and studio")
    if kind == "color" and "color" in environment and not _vec(environment["color"], 3):
        problems.append("environment.color must be three numbers")
    if kind == "hdri":
        if "strength" in environment and (not _is_number(environment["strength"]) or environment["strength"] < 0):
            problems.append("environment.strength must be a non-negative number")
        if "stops" in environment and not _is_number(environment["stops"]):
            problems.append("environment.stops must be a number")
        if "strength" in environment and "stops" in environment:
            problems.append("environment: give strength (a fixed multiplier) or stops (metered level), not both")
        if "file" in environment and (not isinstance(environment["file"], str) or not environment["file"]):
            problems.append("environment.file must be a path to an equirectangular image")
    if "kelvin" in environment and (not _is_number(environment["kelvin"]) or not 1000 <= environment["kelvin"] <= 20000):
        problems.append("environment.kelvin must be between 1000 and 20000")
    for field in ("rotation", "key_azimuth", "sun_elevation", "sun_azimuth"):
        if field in environment and not _is_number(environment[field]):
            problems.append(f"environment.{field} must be a number of degrees")
    for field in ("camera_visible", "glossy_visible"):
        if field in environment and not isinstance(environment[field], bool):
            problems.append(f"environment.{field} must be true or false")
    if "backplate" in environment and not _vec(environment["backplate"], 3):
        problems.append("environment.backplate must be three numbers")
    if kind == "studio":
        emitters = environment.get("emitters", [])
        if not isinstance(emitters, list) or not emitters:
            problems.append("environment.emitters must list at least one emitter for a studio environment")
        else:
            for index, emitter in enumerate(emitters):
                for field in ("azimuth", "elevation", "width", "height", "stops"):
                    if not isinstance(emitter, dict) or not _is_number(emitter.get(field)):
                        problems.append(f"environment.emitters[{index}].{field} must be a number")

    backdrop = preset.get("backdrop", {"type": "none"})
    if not isinstance(backdrop, dict) or backdrop.get("type") not in BACKDROP_TYPES:
        problems.append(f"backdrop.type must be one of {', '.join(BACKDROP_TYPES)}")
    else:
        if "color" in backdrop and not _vec(backdrop["color"], 3):
            problems.append("backdrop.color must be three numbers")
        for field in ("width", "front", "back", "height", "bend_radius", "roughness"):
            if field in backdrop and (not _is_number(backdrop[field]) or backdrop[field] < 0):
                problems.append(f"backdrop.{field} must be a non-negative number")

    haze = preset.get("haze")
    if haze is not None:
        if not isinstance(haze, dict):
            problems.append("haze must be an object")
        else:
            if not _is_number(haze.get("transmittance")) or not 0 < haze["transmittance"] <= 1:
                problems.append("haze.transmittance must be in (0, 1]: the fraction of light left after haze.over radii")
            if not _is_number(haze.get("over")) or haze["over"] <= 0:
                problems.append("haze.over must be a positive number of subject radii")
            if "anisotropy" in haze and (not _is_number(haze["anisotropy"]) or not -0.99 <= haze["anisotropy"] <= 0.99):
                problems.append("haze.anisotropy must be between -0.99 and 0.99")
            if "size" in haze and (not _vec(haze["size"], 3) or min(haze["size"]) <= 0):
                problems.append("haze.size must be [width, depth, height] in subject radii")
            if "compensate" in haze and not isinstance(haze["compensate"], bool):
                problems.append("haze.compensate must be true or false")

    look = preset.get("look", {})
    if not isinstance(look, dict):
        problems.append("look must be an object")
    else:
        if "view_transform" in look and look["view_transform"] not in VIEW_TRANSFORMS:
            problems.append(f"look.view_transform must be one of {', '.join(VIEW_TRANSFORMS)}")
        if "exposure" in look and not _is_number(look["exposure"]):
            problems.append("look.exposure must be a number of stops")
        if look.get("white_balance") is not None and (
                not _is_number(look["white_balance"]) or not 1800 <= look["white_balance"] <= 20000):
            problems.append("look.white_balance must be a colour temperature between 1800 and 20000, or null")
    return problems


def load_preset(reference: str | Path) -> dict:
    """Load a preset from a path, or by bare name from templates/rigs/."""
    path = Path(reference)
    if not path.suffix and not path.exists():
        path = TEMPLATE_DIR / f"{reference}.json"
    if not path.is_file():
        available = ", ".join(sorted(p.stem for p in TEMPLATE_DIR.glob("*.json"))) or "none found"
        raise PresetError(f"preset {reference!r} not found. Bundled presets: {available}")
    try:
        preset = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as problem:
        raise PresetError(f"{path}: not valid JSON ({problem})") from None
    problems = validate_preset(preset)
    if problems:
        raise PresetError(f"{path}:\n  - " + "\n  - ".join(problems))
    return preset


def list_presets() -> list[dict]:
    """Name, title and description of every bundled preset, sorted by name."""
    found = []
    for path in sorted(TEMPLATE_DIR.glob("*.json")):
        preset = json.loads(path.read_text(encoding="utf-8"))
        found.append({"name": preset.get("name", path.stem), "title": preset.get("title", ""),
                      "description": preset.get("description", ""), "path": path.name})
    return found


# --------------------------------------------------------------------------- geometry helpers

def camera_frame(subject_center, camera_position) -> dict:
    """Unit vectors of the horizontal camera frame at the subject: right, away (from camera) and up."""
    bearing = lc.camera_bearing(subject_center, camera_position)
    toward = (math.cos(bearing), math.sin(bearing), 0.0)
    away = (-toward[0], -toward[1], 0.0)
    right = (away[1], -away[0], 0.0)
    return {"bearing": bearing, "toward": toward, "away": away, "right": right, "up": (0.0, 0.0, 1.0)}


def _offset(center, frame, offset, scale) -> tuple[float, float, float]:
    return tuple(
        center[i] + scale * (offset[0] * frame["right"][i] + offset[1] * frame["away"][i] + offset[2] * frame["up"][i])
        for i in range(3)
    )  # type: ignore[return-value]


def sweep_mesh(width: float, front: float, back: float, height: float, bend_radius: float,
               segments: int = 12) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int, int]]]:
    """Vertices and quads of a cyclorama in a local frame: x right, y away from camera, z up, floor at z = 0.

    The floor runs from y = -front to the bend, curves up through a quarter
    circle of `bend_radius` and continues as a wall at y = back up to `height`.
    With bend_radius 0 the floor and wall meet at a hard corner.
    """
    if width <= 0 or front < 0 or back <= 0 or height < 0:
        raise ValueError("sweep dimensions must be positive")
    bend_radius = max(0.0, min(bend_radius, back, height if height > 0 else back))
    profile: list[tuple[float, float]] = [(-front, 0.0)]
    if height <= 0:
        profile.append((back, 0.0))
    else:
        profile.append((back - bend_radius, 0.0))
        if bend_radius > 0:
            for step in range(1, segments + 1):
                angle = (math.pi / 2.0) * step / segments
                profile.append((back - bend_radius + bend_radius * math.sin(angle),
                                bend_radius - bend_radius * math.cos(angle)))
        if height > bend_radius:
            profile.append((back, height))
    vertices: list[tuple[float, float, float]] = []
    for y, z in profile:
        vertices.append((-width / 2.0, y, z))
        vertices.append((width / 2.0, y, z))
    faces = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(profile) - 1)]
    return vertices, faces


def gobo_mesh(pattern: str, count: int, open_fraction: float, size: float
              ) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int, int]]]:
    """Opaque bars of a gobo (cucoloris) in its own plane: x right, y up, z = 0, centred, `size` square.

    "slats" gives `count` horizontal openings between count + 1 bars, like a
    blind; "grid" adds the same bars vertically, like a window frame. The bars
    extend to a solid border of half the gobo size so that light cannot leak
    round the outside.
    """
    if pattern not in GOBO_PATTERNS:
        raise ValueError(f"gobo pattern must be one of {GOBO_PATTERNS}")
    if count < 1 or not 0.0 < open_fraction < 1.0 or size <= 0:
        raise ValueError("gobo needs count >= 1, 0 < open < 1 and a positive size")
    half, outer = size / 2.0, size
    pitch = size / count
    bar = pitch * (1.0 - open_fraction)
    spans: list[tuple[float, float]] = [(-outer, -half + bar / 2.0)]
    spans += [(-half + i * pitch - bar / 2.0, -half + i * pitch + bar / 2.0) for i in range(1, count)]
    spans.append((half - bar / 2.0, outer))
    rects = [(-outer, lo, outer, hi) for lo, hi in spans]
    if pattern == "grid":
        rects += [(lo, -outer, hi, outer) for lo, hi in spans]
    vertices: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int, int]] = []
    for x0, y0, x1, y1 in rects:
        base = len(vertices)
        vertices += [(x0, y0, 0.0), (x1, y0, 0.0), (x1, y1, 0.0), (x0, y1, 0.0)]
        faces.append((base, base + 1, base + 2, base + 3))
    return vertices, faces


def path_inside_box(start, end, box_center, box_size, box_rotation_z: float) -> float:
    """Length of the segment start-end that lies inside a box rotated about Z (slab method)."""
    cos_r, sin_r = math.cos(-box_rotation_z), math.sin(-box_rotation_z)

    def local(point):
        dx, dy = point[0] - box_center[0], point[1] - box_center[1]
        return (dx * cos_r - dy * sin_r, dx * sin_r + dy * cos_r, point[2] - box_center[2])

    a, b = local(start), local(end)
    t0, t1 = 0.0, 1.0
    for axis in range(3):
        half = box_size[axis] / 2.0
        delta = b[axis] - a[axis]
        if abs(delta) < 1e-12:
            if abs(a[axis]) > half:
                return 0.0
            continue
        near, far = (-half - a[axis]) / delta, (half - a[axis]) / delta
        if near > far:
            near, far = far, near
        t0, t1 = max(t0, near), min(t1, far)
        if t0 >= t1:
            return 0.0
    return (t1 - t0) * math.dist(start, end)


# --------------------------------------------------------------------------- resolution

def _light_sizes(light: dict, radius: float) -> dict:
    kind = light["type"]
    if kind == "AREA":
        shape = light.get("shape", "SQUARE")
        size = light["size"]
        size_x, size_y = (size, size) if shape in ("SQUARE", "DISK") else (size[0], size[1])
        return {"shape": shape, "size_x": size_x * radius, "size_y": size_y * radius,
                "spread_deg": float(light.get("spread", 180.0))}
    if kind in ("POINT", "SPOT"):
        out = {"radius": light.get("radius", 0.0) * radius}
        if kind == "SPOT":
            out.update({"cone_deg": float(light["cone"]), "blend": float(light.get("blend", 0.15))})
        return out
    return {"sun_angle_deg": float(light.get("angle", SUN_ANGULAR_DIAMETER_DEG))}


def _apparent(light_type: str, sizes: dict, distance: float) -> dict:
    """Angular size, solid angle and head-on radiance per watt of a resolved light."""
    if light_type == "AREA":
        widest = max(sizes["size_x"], sizes["size_y"])
        narrowest = min(sizes["size_x"], sizes["size_y"])
        return {
            "angular_diameter_deg": lc.angular_diameter_deg(widest, distance),
            "angular_diameter_min_deg": lc.angular_diameter_deg(narrowest, distance),
            "solid_angle_sr": lc.solid_angle_of(sizes["shape"], sizes["size_x"], sizes["size_y"], distance),
        }
    if light_type in ("POINT", "SPOT"):
        radius = sizes["radius"]
        angle = lc.angular_diameter_deg(2.0 * radius, distance)
        return {"angular_diameter_deg": angle, "angular_diameter_min_deg": angle,
                "solid_angle_sr": lc.solid_angle_disk(radius, distance) if radius > 0 else 0.0}
    angle = sizes["sun_angle_deg"]
    half = math.radians(angle) / 2.0
    return {"angular_diameter_deg": angle, "angular_diameter_min_deg": angle,
            "solid_angle_sr": 2.0 * math.pi * (1.0 - math.cos(half))}


def resolve_rig(preset: dict, subject_center=(0.0, 0.0, 0.0), subject_radius: float = 1.0,
                camera_position=(0.0, -5.0, 0.0), floor_z: float | None = None, key_stops: float | None = None,
                key_fill_ratio: float | None = None, ratio_convention: str = "additive",
                sun_distance_radii: float = 12.0) -> dict:
    """Turn a preset into a concrete plan for one subject and camera.

    key_stops overrides the preset's key level (0 = white card at scene-linear 1.0).
    key_fill_ratio rescales every fill-role light so the rig meets that ratio in
    the given convention; the environment is not changed.
    """
    problems = validate_preset(preset)
    if problems:
        raise PresetError("invalid preset:\n  - " + "\n  - ".join(problems))
    if subject_radius <= 0:
        raise PresetError("subject radius must be positive")
    center = tuple(float(v) for v in subject_center)
    camera = tuple(float(v) for v in camera_position)
    if math.dist(center, camera) < 1e-6:
        raise PresetError("camera position coincides with the subject centre")
    preset = copy.deepcopy(preset)
    radius = float(subject_radius)
    frame = camera_frame(center, camera)
    floor_z = center[2] - radius if floor_z is None else float(floor_z)
    key_level = float(preset.get("key_stops", 0.0) if key_stops is None else key_stops)
    key_irradiance = lc.irradiance_for_stops(key_level)
    warnings: list[str] = []
    notes: list[str] = []

    lights = preset.get("lights", [])
    if key_fill_ratio is not None:
        fills = [light for light in lights if light["role"] in FILL_ROLES]
        if not fills:
            raise PresetError("key_fill_ratio was given but the preset has no light with role 'fill' or 'bounce'")
        current = sum(lc.stops_to_factor(light["stops"]) for light in fills)
        wanted = lc.fill_for_ratio(1.0, key_fill_ratio, ratio_convention)
        delta = lc.factor_to_stops(wanted / current)
        for light in fills:
            light["stops"] = light["stops"] + delta

    haze = None
    if preset.get("haze"):
        source = preset["haze"]
        size = [v * radius for v in source.get("size", [16.0, 16.0, 9.0])]
        over = source["over"] * radius
        haze = {
            "density": lc.extinction_for_transmittance(source["transmittance"], over),
            "transmittance": source["transmittance"], "over": over,
            "anisotropy": float(source.get("anisotropy", 0.0)),
            "compensate": bool(source.get("compensate", True)),
            "size": size,
            "center": [center[0], center[1], floor_z + size[2] / 2.0],
            "rotation_z": frame["bearing"] + math.pi / 2.0,
        }

    resolved = []
    for light in lights:
        kind = light["type"]
        stops = float(light.get("stops", 0.0))
        irradiance = key_irradiance * lc.stops_to_factor(stops)
        distance = (sun_distance_radii if kind == "SUN" else light["distance"]) * radius
        aim = _offset(center, frame, light.get("aim", [0.0, 0.0, 0.0]), radius)
        location = lc.orbit_position(aim, frame["bearing"], light["azimuth"], light["elevation"], distance)
        rotation = lc.look_at_euler(location, aim, fallback_up=frame["away"], roll_deg=float(light.get("roll", 0.0)))
        sizes = _light_sizes(light, radius)
        geometry = {}
        if kind == "AREA":
            geometry = {"shape": sizes["shape"], "size_x": sizes["size_x"], "size_y": sizes["size_y"],
                        "spread_deg": sizes["spread_deg"]}
        elif kind in ("POINT", "SPOT"):
            geometry = {"radius": sizes["radius"]}
        power = lc.power_for_irradiance(kind, irradiance, distance, **geometry)
        haze_loss = 0.0
        if haze:
            inside = path_inside_box(location, aim, haze["center"], haze["size"], haze["rotation_z"])
            haze_loss = -lc.factor_to_stops(lc.transmittance(haze["density"], inside))
            if haze["compensate"]:
                power *= lc.stops_to_factor(haze_loss)
        apparent = _apparent(kind, sizes, distance)
        if kind == "AREA":
            radiance = lc.radiance_area(power, sizes["shape"], sizes["size_x"], sizes["size_y"], sizes["spread_deg"])
        elif kind in ("POINT", "SPOT"):
            radiance = lc.radiance_sphere(power, sizes["radius"]) if sizes["radius"] > 0 else math.inf
        else:
            radiance = power / apparent["solid_angle_sr"] if apparent["solid_angle_sr"] > 0 else math.inf
        white = lc.diffuse_radiance(key_irradiance)
        kelvin = float(light["kelvin"]) if "kelvin" in light else None
        tint = [float(v) for v in light.get("tint", [1.0, 1.0, 1.0])]
        base_color = lc.kelvin_to_rgb(kelvin) if kelvin else (1.0, 1.0, 1.0)
        gobo = None
        if light.get("gobo"):
            source = light["gobo"]
            gobo_distance = source["distance"] * radius
            direction = lc._normalize(lc._sub(aim, location))
            vertices, faces = gobo_mesh(source["pattern"], int(source.get("count", 6)),
                                        float(source.get("open", 0.5)), source["size"] * radius)
            gobo = {"pattern": source["pattern"], "count": int(source.get("count", 6)),
                    "open": float(source.get("open", 0.5)), "size": source["size"] * radius,
                    "distance": gobo_distance,
                    "location": [location[i] + direction[i] * gobo_distance for i in range(3)],
                    "rotation_euler": list(rotation),
                    "vertices": [list(v) for v in vertices], "faces": [list(f) for f in faces]}
        visible = {key: True for key in VISIBILITY_KEYS}
        visible.update(light.get("visible", {}))
        entry = {
            "name": light["name"], "role": light["role"], "type": kind,
            "location": list(location), "rotation_euler": list(rotation), "aim": list(aim),
            "distance": distance, "power": power, "irradiance": irradiance,
            "stops_vs_key": stops, "stops_vs_unit": key_level + stops,
            "kelvin": kelvin, "tint": tint,
            "color_linear": [c * t for c, t in zip(base_color, tint)],
            "haze_loss_stops": haze_loss, "gobo": gobo,
            **sizes, **apparent,
            "softness": lc.softness_class(apparent["angular_diameter_deg"]),
            "radiance": radiance,
            "mirror_highlight_vs_key_white": radiance / white,
            "dielectric_highlight_vs_key_white": radiance * lc.fresnel_f0(1.5) / white,
            "visible": visible, "shadow": bool(light.get("shadow", True)),
            "link": {key: light.get("link", {}).get(key) for key in
                     ("receivers", "exclude_receivers", "blockers", "exclude_blockers")},
            "group": light.get("group", light["role"]),
        }
        resolved.append(entry)

        label = f"{light['name']} ({light['role']})"
        if kind != "SUN" and light["distance"] < 1.2:
            warnings.append(f"{label}: {light['distance']:g} radii from the aim point puts the light at or inside the subject")
        if light["role"] in FILL_ROLES and stops > 0:
            warnings.append(f"{label}: fill is {stops:+.2f} stops over the key, so it has become the key")
        if light["role"] in ("rim", "kicker", "back", "hair") and abs(((light["azimuth"] + 180) % 360) - 180) < 95:
            warnings.append(f"{label}: azimuth {light['azimuth']:g} is not behind the subject; it will read as a side light")
        if gobo:
            irradiance_open = irradiance * gobo["open"] ** (2 if gobo["pattern"] == "grid" else 1)
            entry["irradiance_behind_gobo_average"] = irradiance_open
        if kelvin and kelvin > lc.BLENDER_TEMPERATURE_CLAMP_K:
            warnings.append(f"{label}: Blender's light temperature stops changing above 12000 K")
        clip_level = radiance * lc.fresnel_f0(1.5) * lc.stops_to_factor(preset.get("look", {}).get("exposure", 0.0))
        if visible["glossy"] and math.isfinite(radiance) and clip_level > 16.0:
            notes.append(
                f"{label}: its reflection in glossy plastic, glass or wet skin is "
                f"{entry['dielectric_highlight_vs_key_white']:.0f}x key white, a clipped pinpoint; "
                "enlarge the source or turn off its glossy visibility if that is not wanted")
        if visible["glossy"] and not math.isfinite(radiance):
            warnings.append(f"{label}: zero-size light has no visible reflection and makes fireflies on glossy "
                            "surfaces; give it a radius")

    key = next((entry for entry in resolved if entry["role"] == "key"), None)
    fill_total = sum(entry["irradiance"] for entry in resolved if entry["role"] in FILL_ROLES)
    ratios = None
    if key and fill_total > 0:
        ratios = lc.ratio_report(key["irradiance"], fill_total)
    elif key:
        ratios = {"key": key["irradiance"], "fill": 0.0, "source_ratio": None, "additive_ratio": None,
                  "fill_stops_under_key": None, "contrast_stops_key_side_to_shadow_side": None}

    environment = dict(preset.get("environment", {"type": "none"}))
    kind = environment.get("type", "none")
    environment.setdefault("camera_visible", True)
    environment.setdefault("glossy_visible", True)
    environment["bearing_deg"] = math.degrees(frame["bearing"])
    if kind in ("color", "sky", "studio"):
        environment["level"] = lc.stops_to_factor(key_level + environment["stops"])
    if kind == "color":
        base = environment.get("color")
        if base is None:
            base = list(lc.kelvin_to_rgb(environment.get("kelvin", 6500.0)))
        environment["color_linear"] = [float(v) for v in base]
        environment["strength"] = environment["level"]
        environment["ambient_irradiance"] = lc.UNIT_IRRADIANCE * environment["level"] * lc.luminance(base)
    if kind in ("hdri", "studio", "sky"):
        environment["rotation_world_deg"] = math.degrees(frame["bearing"]) + float(environment.get("rotation", 0.0))
    if kind == "hdri":
        if "stops" in environment:
            environment["level"] = lc.stops_to_factor(key_level + environment["stops"])
        else:
            environment.setdefault("strength", 1.0)
    if kind == "sky":
        environment["sun_bearing_deg"] = math.degrees(frame["bearing"]) + float(environment.get("sun_azimuth", 45.0))
        environment.setdefault("sun_elevation", 35.0)
        environment["strength"] = lc.sky_strength_for_level(environment["sun_elevation"],
                                                            key_level + environment["stops"])

    backdrop = dict(preset.get("backdrop", {"type": "none"}))
    if backdrop.get("type", "none") != "none":
        metres = {
            "width": backdrop.get("width", 16.0) * radius,
            "front": backdrop.get("front", 8.0) * radius,
            "back": backdrop.get("back", 5.0) * radius,
            "height": (backdrop.get("height", 7.0) if backdrop["type"] == "sweep" else 0.0) * radius,
            "bend_radius": (backdrop.get("bend_radius", 2.5) if backdrop["type"] == "sweep" else 0.0) * radius,
        }
        local_vertices, faces = sweep_mesh(**metres)
        origin = (center[0], center[1], floor_z)
        vertices = [
            [origin[i] + x * frame["right"][i] + y * frame["away"][i] + z * frame["up"][i] for i in range(3)]
            for x, y, z in local_vertices
        ]
        backdrop.update(metres)
        backdrop.update({"vertices": vertices, "faces": [list(face) for face in faces],
                         "color": backdrop.get("color", [0.8, 0.8, 0.8]),
                         "roughness": backdrop.get("roughness", 0.6)})

    if haze and any(entry["type"] == "SUN" for entry in resolved):
        warnings.append("haze is built as a box, not a world volume, because a world volume blocks sun lights")
    if haze and not any(entry["visible"]["volume_scatter"] for entry in resolved):
        warnings.append("haze has no light with volume_scatter visibility, so no shafts will show")

    look = {"view_transform": "AgX", "look": "None", "exposure": 0.0, "white_balance": None}
    look.update(preset.get("look", {}))

    return {
        "schema": PLAN_SCHEMA,
        "preset": preset["name"], "title": preset["title"],
        "subject": {"center": list(center), "radius": radius, "floor_z": floor_z},
        "camera": {"position": list(camera), "bearing_deg": math.degrees(frame["bearing"])},
        "unit_irradiance": lc.UNIT_IRRADIANCE,
        "key_stops": key_level, "key_irradiance": key_irradiance,
        "lights": resolved, "ratios": ratios,
        "environment": environment, "backdrop": backdrop, "haze": haze, "look": look,
        "warnings": warnings, "notes": notes,
    }


# --------------------------------------------------------------------------- reporting

def format_plan(plan: dict) -> str:
    """Readable table of a resolved plan."""
    lines = [f"{plan['title']}  [{plan['preset']}]",
             f"subject radius {plan['subject']['radius']:.3f} m, key {plan['key_stops']:+.2f} stops "
             f"({plan['key_irradiance']:.3f} W/m2 at the subject)", ""]
    header = f"{'light':<14}{'role':<11}{'type':<6}{'power':>10}  {'dist m':>7}  {'size deg':>8}  {'quality':<12}{'stops':>6}  {'K':>6}"

    def apparent(light: dict) -> str:
        low, high = light["angular_diameter_min_deg"], light["angular_diameter_deg"]
        return f"{high:.1f}" if high - low < 0.05 else f"{low:.0f}x{high:.0f}"

    lines += [header, "-" * len(header)]
    for light in plan["lights"]:
        unit = "W/m2" if light["type"] == "SUN" else "W"
        lines.append(
            f"{light['name']:<14}{light['role']:<11}{light['type']:<6}{light['power']:>8.2f} {unit:<4}"
            f"{light['distance']:>6.2f}  {apparent(light):>8}  {light['softness']:<12}"
            f"{light['stops_vs_key']:>+6.2f}  {(format(light['kelvin'], '.0f') if light['kelvin'] else 'white'):>6}")
    ratios = plan.get("ratios")
    if ratios and ratios.get("source_ratio"):
        lines += ["", f"key : fill = {ratios['source_ratio']:.2f}:1 (source method), "
                      f"{ratios['additive_ratio']:.2f}:1 (key+fill : fill); fill is "
                      f"{ratios['fill_stops_under_key']:.2f} stops under the key"]
    if plan["look"].get("white_balance"):
        lines += ["", f"camera white balance {plan['look']['white_balance']:.0f} K"]
    environment = plan["environment"]
    if environment.get("type", "none") != "none":
        detail = f"environment: {environment['type']}"
        if "level" in environment:
            detail += f", level {environment['level']:.3f} ({environment['stops']:+.2f} stops vs key)"
        lines += ["", detail]
    if plan.get("haze"):
        haze = plan["haze"]
        lines.append(f"haze: density {haze['density']:.4f} per m (transmittance {haze['transmittance']:.2f} over "
                     f"{haze['over']:.2f} m), anisotropy {haze['anisotropy']:.2f}")
    for warning in plan["warnings"]:
        lines.append(f"warning: {warning}")
    for note in plan.get("notes", []):
        lines.append(f"note: {note}")
    return "\n".join(lines)


def _json_safe(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def plan_to_json(plan: dict) -> str:
    """Serialise a plan. Infinite radiances (zero-size lights) become null."""
    return json.dumps(_json_safe(plan), indent=2, sort_keys=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and resolve cinematic-lighting rig presets (no Blender needed).")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list the bundled presets")
    check = commands.add_parser("validate", help="check one or more preset files")
    check.add_argument("presets", nargs="+", help="preset paths or bundled preset names")
    resolve = commands.add_parser("resolve", help="resolve a preset for a subject and camera")
    resolve.add_argument("--preset", required=True, help="preset path or bundled preset name")
    resolve.add_argument("--subject-center", nargs=3, type=float, default=[0.0, 0.0, 0.0], metavar=("X", "Y", "Z"))
    resolve.add_argument("--subject-radius", type=float, default=1.0, help="bounding-sphere radius in metres")
    resolve.add_argument("--camera", nargs=3, type=float, default=[0.0, -5.0, 0.0], metavar=("X", "Y", "Z"))
    resolve.add_argument("--floor-z", type=float, default=None, help="height of the floor; default centre minus radius")
    resolve.add_argument("--key-stops", type=float, default=None, help="key level in stops; 0 puts a white card at 1.0")
    resolve.add_argument("--key-fill-ratio", type=float, default=None, help="rescale the fill lights to this ratio")
    resolve.add_argument("--convention", choices=("additive", "source"), default="additive",
                         help="additive = (key+fill):fill, source = key:fill (default additive)")
    resolve.add_argument("--json", type=Path, default=None, help="write the plan as JSON to this path ('-' for stdout)")
    args = parser.parse_args(argv)

    try:
        if args.command == "list":
            for item in list_presets():
                print(f"{item['name']:<24}{item['title']}")
            return 0
        if args.command == "validate":
            failed = 0
            for reference in args.presets:
                try:
                    load_preset(reference)
                    print(f"ok      {reference}")
                except PresetError as problem:
                    failed += 1
                    print(f"invalid {problem}")
            return 1 if failed else 0
        plan = resolve_rig(load_preset(args.preset), args.subject_center, args.subject_radius, args.camera,
                           args.floor_z, args.key_stops, args.key_fill_ratio, args.convention)
        if args.json is not None and str(args.json) == "-":
            print(plan_to_json(plan))
            return 0
        print(format_plan(plan))
        if args.json is not None:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(plan_to_json(plan) + "\n", encoding="utf-8")
            print(f"\nwrote {args.json}")
        return 0
    except (PresetError, ValueError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
