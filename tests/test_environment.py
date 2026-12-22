"""Radiance .hdr round trips and environment generation."""
import json
import math

import pytest

import lightcore as lc
import make_environment as me
from conftest import ROOT


@pytest.mark.parametrize("rle", [True, False])
def test_hdr_round_trip(tmp_path, rle):
    width, height = 32, 16
    pixels = [(x % 7) * 0.25 * (1 + y) for y in range(height) for x in range(width) for _ in range(3)]
    me.write_hdr(tmp_path / "a.hdr", width, height, pixels, rle=rle)
    w, h, back = me.read_hdr(tmp_path / "a.hdr")
    assert (w, h) == (width, height)
    assert max(abs(a - b) / max(a, 1e-6) for a, b in zip(pixels, back) if a) < 0.01


def test_read_rejects_other_files(tmp_path):
    (tmp_path / "x.hdr").write_bytes(b"not an image")
    with pytest.raises(me.EnvironmentSpecError):
        me.read_hdr(tmp_path / "x.hdr")


@pytest.mark.parametrize("azimuth,elevation", [(0, 0), (90, 20), (-120, 45)])
def test_emitter_level_and_direction(azimuth, elevation):
    spec = {"emitters": [{"azimuth": azimuth, "elevation": elevation, "width": 30, "height": 30, "stops": -1}]}
    info = me.analyse_environment(*me.studio_environment(spec, 256))
    assert info["irradiance_key_facing"] == pytest.approx(lc.UNIT_IRRADIANCE / 2, rel=0.01)
    assert info["key_bearing_deg"] == pytest.approx(azimuth, abs=1.5)
    assert info["key_elevation_deg"] == pytest.approx(elevation, abs=1.5)


def test_pixel_mapping_round_trip():
    for x, y in ((0, 0), (10, 5), (63, 31)):
        assert me.direction_to_pixel(me.pixel_direction(x, y, 64, 32), 64, 32) == pytest.approx((x, y))


def test_uniform_environment_delivers_pi_times_radiance():
    info = me.analyse_environment(128, 64, [1.0] * (128 * 64 * 3))
    assert info["irradiance_up"] == pytest.approx(math.pi, rel=0.001)


@pytest.mark.parametrize("path", sorted((ROOT / "templates" / "environments").glob("*.json")), ids=lambda p: p.stem)
def test_environment_templates(path):
    assert me.validate_spec(json.loads(path.read_text(encoding="utf-8"))) == []
