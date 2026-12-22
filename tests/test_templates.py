"""The templates and example presets load and are internally consistent."""
import json

import pytest
import yaml

import rigplan
from conftest import ROOT


def test_lighting_brief():
    brief = yaml.safe_load((ROOT / "templates" / "lighting_brief.yaml").read_text(encoding="utf-8"))
    assert brief["schema"] == "cinematic-lighting/brief/1"
    assert brief["contrast"]["key_fill_ratio"] > 1 and brief["acceptance"]
    assert brief["view_transform"] in rigplan.VIEW_TRANSFORMS


def test_hero_rig_resolves():
    preset = rigplan.load_preset(ROOT / "examples" / "advanced" / "hero_rig.json")
    plan = rigplan.resolve_rig(preset, (0, 0, 0.136), 0.19, (0, -1.15, 0.36))
    assert plan["ratios"]["additive_ratio"] == pytest.approx(5.0)


@pytest.mark.parametrize("path", sorted((ROOT / "examples" / "intermediate").glob("*_*.json")), ids=lambda p: p.stem)
def test_variant_lists_name_real_presets(path, monkeypatch):
    monkeypatch.chdir(ROOT)
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):  # a rig preset sitting beside the lists
        assert rigplan.validate_preset(data) == []
        return
    for variant in data:
        assert variant["label"]
        rigplan.load_preset(variant["preset"])
