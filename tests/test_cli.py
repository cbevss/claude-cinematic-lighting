"""Every command-line script answers --help; the calculators and the sheet builder work end to end."""
import json
import subprocess
import sys

import pytest

from conftest import ROOT

SCRIPTS = ROOT / "scripts"


def run(*args, **kwargs):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, **kwargs)


@pytest.mark.parametrize("name", ["light_calc.py", "rigplan.py", "make_environment.py", "contact_sheet.py"])
def test_help(name):
    done = run(SCRIPTS / name, "--help")
    assert done.returncode == 0, done.stderr
    assert "usage" in done.stdout


@pytest.mark.parametrize("command", [
    ["kelvin", "3200", "5600", "--camera", "4400"], ["gel", "--from", "3200", "--to", "5600"],
    ["gel", "--from", "3200", "--gel", "full_ctb"], ["ratio", "--ratio", "4"], ["ratio", "--key", "12", "--fill", "3"],
    ["falloff", "--distance", "1.5", "--depth", "0.6"], ["softness", "--size", "1.2", "0.8", "--distance", "2"],
    ["mirror", "--face-azimuth", "-20", "--camera-elevation", "8"],
    ["power", "--type", "area", "--size", "1.2", "0.8", "--distance", "2"],
    ["exposure", "--aperture", "2.8", "--shutter", "1/50", "--iso", "800"],
    ["haze", "--transmittance", "0.7", "--over", "6", "--anisotropy", "0.6"],
])
def test_calculator_commands(command):
    done = run(SCRIPTS / "light_calc.py", "--json", *command)
    assert done.returncode == 0, done.stderr
    json.loads(done.stdout)


def test_calculator_error_exit_code():
    done = run(SCRIPTS / "light_calc.py", "ratio")
    assert done.returncode == 2 and "exactly one" in done.stderr


def test_contact_sheet(tmp_path):
    image = pytest.importorskip("PIL.Image")
    image.new("RGB", (64, 36), (90, 40, 20)).save(tmp_path / "a.png")
    (tmp_path / "summary.json").write_text(json.dumps([{"label": "A", "image": "a.png", "lights": 1}]))
    done = run(SCRIPTS / "contact_sheet.py", tmp_path, "--out", tmp_path / "s.jpg", "--width", "300", "--columns", "1")
    assert done.returncode == 0, done.stderr
    assert image.open(tmp_path / "s.jpg").width == 300
