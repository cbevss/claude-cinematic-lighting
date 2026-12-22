"""Integration tests that need Blender. They skip when none is available.

Blender is found on PATH, or set BLENDER_CMD to the command that starts it
(it may include arguments, for example a wrapper script; use forward slashes).
"""
import json
import os
import shlex
import shutil
import subprocess
import sys

import pytest

from conftest import ROOT

SCRIPTS = ROOT / "scripts"


def blender_command():
    if os.environ.get("BLENDER_CMD"):
        return shlex.split(os.environ["BLENDER_CMD"])
    found = shutil.which("blender")
    return [found, "-b"] if found else None


pytestmark = pytest.mark.skipif(blender_command() is None, reason="Blender not available (PATH or BLENDER_CMD)")


def blender(script, *args, blend=None, expect=0):
    command = [*blender_command(), *([str(blend)] if blend else []), "--python-exit-code", "1",
               "--python", str(script), "--", *map(str, args)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=2700)
    assert done.returncode == expect or (expect and done.returncode), done.stdout[-3000:] + done.stderr[-3000:]
    return done.stdout


@pytest.fixture(scope="module")
def lit(tmp_path_factory):
    folder = tmp_path_factory.mktemp("lit")
    blender(SCRIPTS / "build_light_rig.py", "--demo", "--preset", "three_point", "--key-fill-ratio", "4",
            "--save", folder / "lit.blend")
    return folder


def test_meter_agrees_with_the_plan(lit):
    blender(SCRIPTS / "meter_scene.py", "--json", lit / "meter.json", blend=lit / "lit.blend")
    result = json.loads((lit / "meter.json").read_text(encoding="utf-8"))
    readings = {r["name"]: r["toward_source_stops"] for r in result["readings"]}
    assert readings["Key"] == pytest.approx(0.0, abs=0.03)
    assert readings["Fill"] == pytest.approx(-1.585, abs=0.03)
    assert readings["Back"] == pytest.approx(0.5, abs=0.03)
    assert result["ratios"]["additive_ratio"] == pytest.approx(4.0, rel=0.02)


def test_light_and_shadow_linking_round_trip(lit):
    blender(SCRIPTS / "light_link.py", "--light", "Back", "--only", "Matte", "--no-shadow-from", "Cap",
            "--save", lit / "linked.blend", blend=lit / "lit.blend")
    out = blender(SCRIPTS / "light_link.py", "--list", blend=lit / "linked.blend")
    listed = json.loads(out[out.index("{"):out.rindex("}") + 1])
    assert listed["Back"] == {"receiver": {"Matte": "INCLUDE"}, "blocker": {"Cap": "EXCLUDE"}}


@pytest.mark.parametrize("script", ["build_light_rig.py", "meter_scene.py", "light_link.py", "compare_rigs.py",
                                    "read_frame.py"])
def test_help(script):
    assert "usage" in blender(SCRIPTS / script, "--help")


def test_world_meter_finds_the_window(tmp_path):
    done = subprocess.run([sys.executable, str(SCRIPTS / "make_environment.py"), "studio", "--spec",
                           str(ROOT / "templates" / "environments" / "window_side.json"), "--out",
                           str(tmp_path / "window.hdr")], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    blender(SCRIPTS / "build_light_rig.py", "--demo", "--preset", "environment_studio", "--hdri",
            tmp_path / "window.hdr", "--hdri-key-azimuth", "-50", "--hdri-stops", "0", "--save", tmp_path / "w.blend")
    blender(SCRIPTS / "meter_scene.py", "--json", tmp_path / "m.json", blend=tmp_path / "w.blend")
    world = json.loads((tmp_path / "m.json").read_text(encoding="utf-8"))["readings"][-1]
    assert world["azimuth_deg"] == pytest.approx(-50, abs=6)  # the dim room pulls it slightly
    assert world["toward_source_stops"] == pytest.approx(0.0, abs=0.1)
    assert world["key_side_to_shadow_side"] > 4


def test_frame_reader(tmp_path):
    blender(SCRIPTS / "build_light_rig.py", "--demo", "--preset", "key_only", "--width", "240", "--height", "136",
            "--samples", "16", "--save", tmp_path / "k.blend", "--render", tmp_path / "k.exr")
    blender(SCRIPTS / "read_frame.py", tmp_path / "k.exr", "--object", "Matte", "--region", "corner", "0", "0", "0.1",
            "0.1", "--pair", "Matte", "corner", "--json", tmp_path / "f.json", blend=tmp_path / "k.blend")
    result = json.loads((tmp_path / "f.json").read_text(encoding="utf-8"))
    x, _, w, _ = result["regions"]["Matte"]["box"]
    assert x > 0.5 and w > 0.1  # the matte sphere stands right of centre
    assert result["pairs"][0]["stops"] > 1.0
    blender(SCRIPTS / "read_frame.py", tmp_path / "k.exr", "--object", "Matte", "--pair", "Matte", "Matte",
            "--min-separation", "1", blend=tmp_path / "k.blend", expect=1)
