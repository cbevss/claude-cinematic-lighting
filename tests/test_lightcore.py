"""Known-answer tests for the lighting maths."""
import math

import pytest

import lightcore as lc


def test_ratio_conventions_differ_by_the_fill_on_the_key_side():
    # One stop between key and fill: 2:1 comparing sources, 3:1 comparing sides.
    assert lc.lighting_ratio(2.0, 1.0, "source") == 2.0
    assert lc.lighting_ratio(2.0, 1.0, "additive") == 3.0
    # ASC worked example: key 800 fc, fill 200 fc is 5:1.
    assert lc.lighting_ratio(800, 200) == 5.0


@pytest.mark.parametrize("ratio", [1.5, 2, 4, 8])
@pytest.mark.parametrize("convention", ["additive", "source"])
def test_fill_for_ratio_round_trips(ratio, convention):
    assert lc.lighting_ratio(3.0, lc.fill_for_ratio(3.0, ratio, convention), convention) == pytest.approx(ratio)


def test_inverse_square_and_falloff():
    assert lc.inverse_square(100.0, 1.0, 2.0) == 25.0
    assert lc.falloff_stops(1.0, 1.0) == pytest.approx(2.0)
    assert lc.distance_for_stop_change(2.0, -2.0) == pytest.approx(4.0)


def test_planckian_locus_against_reference_chromaticities():
    # CIE illuminant A is a 2856 K blackbody: x = 0.44757, y = 0.40745.
    x, y = lc.planckian_xy(2856)
    assert x == pytest.approx(0.44757, abs=6e-4)
    assert y == pytest.approx(0.40745, abs=6e-4)


def test_kelvin_rgb_matches_blender_temperature_color():
    # Values read from Light.temperature_color in Blender 5.3.1.
    reference = {3200: (1.6794, 0.866, 0.3259), 6500: (1.0426, 0.9841, 1.0353), 10000: (0.8714, 0.9949, 1.4305)}
    for kelvin, rgb in reference.items():
        assert lc.kelvin_to_rgb(kelvin) == pytest.approx(rgb, abs=0.006)
        assert lc.luminance(lc.kelvin_to_rgb(kelvin)) == pytest.approx(1.0)


def test_kelvin_range():
    for bad in (999, 25001):
        with pytest.raises(ValueError):
            lc.planckian_xy(bad)


def test_gels_match_published_mired_shifts():
    assert lc.gel_shift("three_quarter_ctb") == pytest.approx(-100, abs=0.5)
    assert lc.apply_gel(3200, "full_ctb") == pytest.approx(5500)
    assert lc.gel_loss_stops("full_ctb") == pytest.approx(1.474, abs=0.001)


def test_exposure_value():
    assert lc.ev100(1.0, 1.0) == 0.0
    assert lc.ev100(8.0, 1 / 125) == pytest.approx(12.97, abs=0.01)
    assert lc.ev100(2.8, 1 / 50, 800) == pytest.approx(lc.ev100(2.8, 1 / 50) - 3.0)
    assert lc.incident_lux_from_ev(0) == 2.5


# Scene-linear readings of a white card rendered with Cycles 5.3.1 CPU (value * pi = irradiance).
@pytest.mark.parametrize("shape,sx,sy,distance,spread,rendered", [
    ("SQUARE", 1, 1, 1, 180, 3.8109), ("SQUARE", 1, 1, 4, 180, 0.3102), ("RECTANGLE", 2, 0.5, 1, 180, 3.1463),
    ("DISK", 1, 1, 1, 180, 4.0528), ("ELLIPSE", 1.6, 0.8, 1, 180, 3.6729), ("SQUARE", 0.1, 0.1, 2, 90, 5.7835),
    ("SQUARE", 0.1, 0.1, 2, 60, 13.1403), ("SQUARE", 1, 1, 1, 60, 15.7045),
])
def test_area_light_irradiance_matches_cycles(shape, sx, sy, distance, spread, rendered):
    assert lc.irradiance_area(50, shape, sx, sy, distance, spread) / math.pi == pytest.approx(rendered, rel=0.002)


def test_point_light_irradiance_matches_cycles():
    assert lc.irradiance_point(100, 2) / math.pi == pytest.approx(0.6333, abs=1e-4)
    assert lc.irradiance_point(100, 1, 0.5) / math.pi == pytest.approx(2.0263, abs=1e-3)


def test_power_solver_inverts_irradiance():
    power = lc.power_for_irradiance("AREA", math.pi, 2.0, shape="RECTANGLE", size_x=1.2, size_y=0.8)
    assert lc.irradiance_area(power, "RECTANGLE", 1.2, 0.8, 2.0) == pytest.approx(math.pi)


def test_solid_angles():
    # A face of a cube seen from its centre subtends a sixth of the sphere.
    assert lc.solid_angle_rect(2.0, 2.0, 1.0) == pytest.approx(4 * math.pi / 6)
    assert lc.solid_angle_disk(1.0, 1e-9) == pytest.approx(2 * math.pi)


def test_optics():
    assert lc.fresnel_f0(1.5) == pytest.approx(0.04)
    assert lc.transmittance(lc.extinction_for_transmittance(0.7, 6.0), 6.0) == pytest.approx(0.7)
    assert lc.henyey_greenstein(0.3, 0.0) == pytest.approx(1 / (4 * math.pi))
    steps = 20000
    total = sum(lc.henyey_greenstein(-1 + (i + 0.5) * 2 / steps, 0.6) for i in range(steps)) * 2 / steps * 2 * math.pi
    assert total == pytest.approx(1.0, abs=1e-4)
    assert lc.phase_gain(0, 0.6) == pytest.approx(10.0)


def test_orbit_and_look_at():
    bearing = lc.camera_bearing((0, 0, 0), (0, -5, 0))
    assert lc.orbit_position((0, 0, 0), bearing, 90, 0, 2) == pytest.approx((2, 0, 0), abs=1e-9)  # camera right
    assert lc.orbit_position((0, 0, 0), bearing, 180, 0, 2) == pytest.approx((0, 2, 0), abs=1e-9)  # behind
    assert lc.look_at_euler((0, 0, 3), (0, 0, 0)) == pytest.approx((0, 0, 0), abs=1e-9)
    assert lc.look_at_euler((0, -3, 0), (0, 0, 0)) == pytest.approx((math.pi / 2, 0, 0), abs=1e-9)


def test_dominant_direction_from_opposed_cards():
    # A distant source along (1, 0, 1) over an even dome: the dome cancels, the source does not.
    c = math.sqrt(0.5)
    direction, length = lc.dominant_direction((3 * c + 0.5, 0.5, 3 * c + 0.5), (0.5, 0.5, 0.5))
    assert direction == pytest.approx((c, 0, c)) and length == pytest.approx(3.0)
    assert lc.dominant_direction((1, 1, 1), (1, 1, 1))[0] is None


def test_region_stats():
    luma = [0.0, 0.0, 0.5, 0.5, 0.0, 0.0, 0.5, 20.0]  # 4 x 2, top row first
    right = lc.region_stats(luma, 4, 2, (0.5, 0.0, 0.5, 1.0))
    assert right["pixels"] == 4 and right["clipped_percent"] == 25.0 and right["peak"] == 20.0
    top = lc.region_stats(luma, 4, 2, (0.5, 0.0, 0.5, 0.5))
    assert top["mean_stops"] == pytest.approx(-1.0) and top["clipped_percent"] == 0.0
    assert lc.region_stats(luma, 4, 2, (0, 0, 0.5, 1))["mean_stops"] is None
    with pytest.raises(ValueError):
        lc.region_stats(luma, 4, 2, (0.8, 0, 0.5, 1))


def test_mirror_source_direction():
    assert lc.mirror_source_direction(30, 0, 0) == pytest.approx((60, 0))  # turning a face moves its reflection twice
    assert lc.mirror_source_direction(0, 0, 10) == pytest.approx((0, -10))  # upright face, high camera: the table
    assert lc.mirror_source_direction(0, 20, 10) == pytest.approx((0, 30))
    with pytest.raises(ValueError):
        lc.mirror_source_direction(120, 0, 0)
