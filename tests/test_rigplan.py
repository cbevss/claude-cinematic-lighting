"""Preset validation and resolution, without Blender."""
import copy
import json
import math

import pytest

import lightcore as lc
import rigplan
from conftest import ROOT

PRESETS = sorted(p.stem for p in (ROOT / "templates" / "rigs").glob("*.json"))


@pytest.mark.parametrize("name", PRESETS)
def test_every_preset_resolves(name):
    plan = rigplan.resolve_rig(rigplan.load_preset(name), (0, 0, 0.2), 0.2, (0, -1.2, 0.35))
    assert plan["preset"] == name
    json.loads(rigplan.plan_to_json(plan))
    for light in plan["lights"]:
        assert light["power"] > 0


def test_levels_in_the_plan_are_what_was_asked():
    plan = rigplan.resolve_rig(rigplan.load_preset("three_point"), (0, 0, 0), 1.0, (0, -5, 0), key_stops=1.0)
    for light in plan["lights"]:
        geometry = {k: light[k] for k in ("shape", "size_x", "size_y", "spread_deg")}
        got = lc.irradiance_from_light("AREA", light["power"], light["distance"], **geometry)
        assert math.log2(got / lc.UNIT_IRRADIANCE) == pytest.approx(1.0 + light["stops_vs_key"])


@pytest.mark.parametrize("ratio", [2, 4, 8])
def test_key_fill_ratio_override(ratio):
    plan = rigplan.resolve_rig(rigplan.load_preset("three_point"), key_fill_ratio=ratio)
    assert plan["ratios"]["additive_ratio"] == pytest.approx(ratio)


def test_rig_follows_the_camera_and_scales_with_the_subject():
    preset = rigplan.load_preset("key_only")
    front = rigplan.resolve_rig(preset, (0, 0, 0), 1.0, (0, -5, 0))["lights"][0]
    turned = rigplan.resolve_rig(preset, (0, 0, 0), 1.0, (5, 0, 0))["lights"][0]
    x, y, z = front["location"]
    assert turned["location"] == pytest.approx([-y, x, z])
    double = rigplan.resolve_rig(preset, (0, 0, 0), 2.0, (0, -5, 0))["lights"][0]
    assert double["distance"] == pytest.approx(2 * front["distance"])
    assert double["power"] == pytest.approx(4 * front["power"])  # same level, inverse square
    assert double["angular_diameter_deg"] == pytest.approx(front["angular_diameter_deg"])  # same softness


def test_haze_compensation_raises_power_by_the_loss():
    preset = rigplan.load_preset("volumetric_shafts")
    with_haze = rigplan.resolve_rig(preset)
    preset["haze"]["compensate"] = False
    without = rigplan.resolve_rig(preset)
    light = with_haze["lights"][0]
    assert light["power"] / without["lights"][0]["power"] == pytest.approx(2 ** light["haze_loss_stops"])


def test_validation_reports_problems():
    preset = copy.deepcopy(rigplan.load_preset("three_point"))
    preset["lights"][1]["role"] = "key"
    preset["lights"][2]["size"] = [1, 1]
    preset["look"]["view_transform"] = "Cinematic"
    problems = "\n".join(rigplan.validate_preset(preset))
    for expected in ("exactly one light", "one positive number", "view_transform", "stops 0"):
        assert expected in problems


def test_bad_requests():
    with pytest.raises(rigplan.PresetError):
        rigplan.load_preset("nope")
    with pytest.raises(rigplan.PresetError):
        rigplan.resolve_rig(rigplan.load_preset("key_only"), key_fill_ratio=4)
    with pytest.raises(rigplan.PresetError):
        rigplan.resolve_rig(rigplan.load_preset("key_only"), subject_radius=0)


def test_sweep_and_gobo_geometry():
    vertices, faces = rigplan.sweep_mesh(4, 2, 1, 3, 0.5)
    assert min(v[2] for v in vertices) == 0 and max(v[2] for v in vertices) == 3
    assert len(faces) == len(vertices) // 2 - 1
    vertices, faces = rigplan.gobo_mesh("slats", 5, 0.4, 2.0)
    assert len(faces) == 6  # count + 1 bars
    inside = sum((max(y0, -1), min(y1, 1)) [1] - max(y0, -1)
                 for y0, y1 in ((vertices[f[0]][1], vertices[f[2]][1]) for f in faces))
    assert inside / 2.0 == pytest.approx(1 - 0.4)


def test_path_inside_box():
    assert rigplan.path_inside_box((-10, 0, 0), (0, 0, 0), (0, 0, 0), (4, 4, 4), 0.0) == pytest.approx(2.0)
    assert rigplan.path_inside_box((5, 5, 5), (6, 6, 6), (0, 0, 0), (2, 2, 2), 0.3) == 0.0
