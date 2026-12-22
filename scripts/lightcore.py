#!/usr/bin/env python3
"""Lighting maths for the cinematic-lighting skill. Standard library only, no bpy.

Everything here is importable in CI without Blender:

    colour temperature   kelvin_to_rgb, planckian_xy, mired, mired_shift, GELS
    stops and ratios     lighting_ratio, fill_for_ratio, ratio_report, falloff_stops
    exposure             ev100, incident_lux_from_ev, blender_exposure_for_ev100
    Blender light units  irradiance_point, irradiance_area, irradiance_sun,
                         power_for_irradiance, radiance_area, radiance_sphere
    softness             angular_diameter_deg, solid_angle_rect, penumbra_width
    reflections          highlight_to_white_ratio, fresnel_f0
    volumes              transmittance, extinction_for_transmittance, henyey_greenstein
    placement            orbit_position, look_at_euler, camera_bearing

Unit convention used throughout (measured with Cycles in Blender 5.3.1, see
references/fundamentals.md): "irradiance" E is in Blender's W/m2. A perfectly
diffuse surface of albedo a lit with E renders at scene-linear a * E / pi, so
E = pi (UNIT_IRRADIANCE) puts a white card at 1.0 and an 18 % grey card at 0.18.
"""
from __future__ import annotations

import math
from typing import Iterable, Sequence

Vec3 = tuple[float, float, float]

UNIT_IRRADIANCE = math.pi
"""Irradiance (Blender W/m2) at which a white diffuse surface renders at 1.0."""

BLENDER_TEMPERATURE_CLAMP_K = 12000.0
"""Light.temperature_color stops changing above this value in Blender 5.3.1."""

LUMINOUS_EFFICACY_LM_PER_W = 683.0
"""Convention used to bridge photometric units to Blender watts (see blender_exposure_for_ev100)."""

# IEC 61966-2-1:1999 amendment 1 (2003), XYZ (D65, Y = 1) to linear sRGB / Rec.709.
XYZ_TO_REC709 = (
    (3.2406255, -1.5372080, -0.4986286),
    (-0.9689307, 1.8757561, 0.0415175),
    (0.0557101, -0.2040211, 1.0569959),
)
REC709_LUMA = (0.2126, 0.7152, 0.0722)


# --------------------------------------------------------------------------- colour temperature

def planckian_xy(kelvin: float) -> tuple[float, float]:
    """CIE 1931 xy chromaticity of a blackbody at `kelvin` (1000 K to 25000 K).

    1667 K and above uses the cubic spline of Kim et al. (2002); 1000 K to 1667 K
    uses Krystek's (1985) rational approximation in CIE 1960 uv. Against a direct
    integration of Planck's law over the CIE 1931 2 degree observer both stay
    within 0.0006 in xy over their ranges.
    """
    t = float(kelvin)
    if not 1000.0 <= t <= 25000.0:
        raise ValueError(f"colour temperature {kelvin} K is outside the supported range 1000-25000 K")
    if t < 1667.0:
        u = (0.860117757 + 1.54118254e-4 * t + 1.28641212e-7 * t * t) / (
            1.0 + 8.42420235e-4 * t + 7.08145163e-7 * t * t)
        v = (0.317398726 + 4.22806245e-5 * t + 4.20481691e-8 * t * t) / (
            1.0 - 2.89741816e-5 * t + 1.61456053e-7 * t * t)
        denominator = 2.0 * u - 8.0 * v + 4.0
        return 3.0 * u / denominator, 2.0 * v / denominator
    if t <= 4000.0:
        x = -0.2661239e9 / t ** 3 - 0.2343580e6 / t ** 2 + 0.8776956e3 / t + 0.179910
    else:
        x = -3.0258469e9 / t ** 3 + 2.1070379e6 / t ** 2 + 0.2226347e3 / t + 0.240390
    if t <= 2222.0:
        y = -1.1063814 * x ** 3 - 1.34811020 * x ** 2 + 2.18555832 * x - 0.20219683
    elif t <= 4000.0:
        y = -0.9549476 * x ** 3 - 1.37418593 * x ** 2 + 2.09137015 * x - 0.16748867
    else:
        y = 3.0817580 * x ** 3 - 5.87338670 * x ** 2 + 3.75112997 * x - 0.37001483
    return x, y


def xy_to_rec709(x: float, y: float) -> Vec3:
    """Linear Rec.709 RGB of chromaticity (x, y) at luminance Y = 1. May be negative when out of gamut."""
    if y <= 0.0:
        raise ValueError("chromaticity y must be positive")
    big_x, big_z = x / y, (1.0 - x - y) / y
    return tuple(row[0] * big_x + row[1] + row[2] * big_z for row in XYZ_TO_REC709)  # type: ignore[return-value]


def luminance(rgb: Sequence[float]) -> float:
    """Rec.709 relative luminance of a linear RGB triple."""
    return sum(weight * channel for weight, channel in zip(REC709_LUMA, rgb))


def kelvin_to_rgb(kelvin: float, normalize: str = "luminance", clip: bool = True) -> Vec3:
    """Linear Rec.709 RGB of a blackbody.

    normalize="luminance" keeps luminance at 1 so that changing the temperature
    does not change exposure; this is what Blender's Light.temperature does and
    the result matches Light.temperature_color to within 0.006 per channel from
    1900 K to 10000 K. normalize="max" scales the largest channel to 1 (a colour
    swatch, darker in exposure terms). normalize="none" returns the raw
    Y = 1 conversion, which is identical to "luminance" when nothing is clipped.

    Below about 1900 K the blue channel is negative in Rec.709; clip=True sets
    it to zero, as Blender does.
    """
    rgb = list(xy_to_rec709(*planckian_xy(kelvin)))
    if clip:
        rgb = [max(0.0, channel) for channel in rgb]
    if normalize == "luminance":
        scale = 1.0 / luminance(rgb)
    elif normalize == "max":
        scale = 1.0 / max(rgb)
    elif normalize == "none":
        scale = 1.0
    else:
        raise ValueError("normalize must be 'luminance', 'max' or 'none'")
    return tuple(channel * scale for channel in rgb)  # type: ignore[return-value]


def linear_to_srgb(value: float) -> float:
    """sRGB transfer function (IEC 61966-2-1), input clamped to 0-1."""
    value = min(1.0, max(0.0, value))
    return 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1.0 / 2.4) - 0.055


def srgb_to_linear(value: float) -> float:
    """Inverse sRGB transfer function."""
    value = min(1.0, max(0.0, value))
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def rgb_to_hex(rgb: Sequence[float]) -> str:
    """Display hex string of a linear RGB triple after scaling its largest channel to 1."""
    peak = max(max(rgb), 1e-12)
    return "#" + "".join(f"{round(linear_to_srgb(max(0.0, c) / peak) * 255):02x}" for c in rgb)


def mired(kelvin: float) -> float:
    """Micro reciprocal degrees: 1e6 / K. Equal mired steps look like equal colour steps."""
    if kelvin <= 0:
        raise ValueError("kelvin must be positive")
    return 1.0e6 / kelvin


def kelvin_from_mired(value: float) -> float:
    if value <= 0:
        raise ValueError("mired value must be positive")
    return 1.0e6 / value


def mired_shift(kelvin_from: float, kelvin_to: float) -> float:
    """Shift a gel must provide to turn `kelvin_from` into `kelvin_to`. Positive warms (CTO), negative cools (CTB)."""
    return mired(kelvin_to) - mired(kelvin_from)


def shift_kelvin(kelvin: float, shift_mired: float) -> float:
    """Colour temperature of a source after a gel with the given mired shift."""
    return kelvin_from_mired(mired(kelvin) + shift_mired)


# Rosco Cinegel conversion gels: (source K, result K) as published in the Cinegel catalogue.
GELS: dict[str, tuple[float, float]] = {
    "full_ctb": (3200.0, 5500.0),
    "three_quarter_ctb": (3200.0, 4700.0),
    "half_ctb": (3200.0, 4100.0),
    "third_ctb": (3200.0, 3800.0),
    "quarter_ctb": (3200.0, 3500.0),
    "eighth_ctb": (3200.0, 3300.0),
    "full_cto": (5500.0, 2900.0),
    "three_quarter_cto": (5500.0, 3200.0),
    "half_cto": (5500.0, 3800.0),
    "quarter_cto": (5500.0, 4500.0),
    "eighth_cto": (5500.0, 4900.0),
}


# Transmission of the same filters, from the same catalogue entries.
GEL_TRANSMISSION: dict[str, float] = {
    "full_ctb": 0.36, "three_quarter_ctb": 0.41, "half_ctb": 0.52, "third_ctb": 0.64, "quarter_ctb": 0.74,
    "eighth_ctb": 0.81, "full_cto": 0.47, "three_quarter_cto": 0.58, "half_cto": 0.73, "quarter_cto": 0.81,
    "eighth_cto": 0.92,
}


def gel_loss_stops(name: str) -> float:
    """Stops of light a named gel absorbs. A Blender light colour does not lose this; subtract it yourself."""
    gel_shift(name)  # validates the name
    return -math.log2(GEL_TRANSMISSION[name])


def gel_shift(name: str) -> float:
    """Mired shift of a named conversion gel, derived from its catalogue conversion."""
    try:
        source, result = GELS[name]
    except KeyError:
        raise ValueError(f"unknown gel {name!r}; choose from {', '.join(sorted(GELS))}") from None
    return mired_shift(source, result)


def apply_gel(kelvin: float, name: str) -> float:
    """Colour temperature of a `kelvin` source behind the named gel."""
    return shift_kelvin(kelvin, gel_shift(name))


def white_balanced_rgb(light_kelvin: float, camera_kelvin: float) -> Vec3:
    """How a `light_kelvin` source reads when the camera is balanced for `camera_kelvin`.

    A per-channel (von Kries style) division in linear Rec.709, renormalised to
    luminance 1. It predicts the direction and rough size of a warm/cool
    contrast; Blender's own view white balance performs the adaptation properly.
    """
    light, white = kelvin_to_rgb(light_kelvin), kelvin_to_rgb(camera_kelvin)
    rgb = [l / max(w, 1e-9) for l, w in zip(light, white)]
    scale = 1.0 / luminance(rgb)
    return tuple(c * scale for c in rgb)  # type: ignore[return-value]


# --------------------------------------------------------------------------- stops and ratios

def stops_to_factor(stops: float) -> float:
    """Linear intensity factor of a number of stops (+1 stop = x2)."""
    return 2.0 ** stops


def factor_to_stops(factor: float) -> float:
    if factor <= 0:
        raise ValueError("factor must be positive")
    return math.log2(factor)


def lighting_ratio(key: float, fill: float, convention: str = "additive") -> float:
    """Lighting ratio from key and fill illuminance measured separately at the subject.

    "additive" is the cinematography convention (key + fill) : fill, comparing the
    key side, which also receives the fill, with the shadow side. "source" is the
    plain key : fill comparison. One stop of difference is 2:1 by the source
    method and 3:1 by the additive method.
    """
    if key < 0 or fill <= 0:
        raise ValueError("key must be non-negative and fill positive")
    if convention == "additive":
        return (key + fill) / fill
    if convention == "source":
        return key / fill
    raise ValueError("convention must be 'additive' or 'source'")


def fill_for_ratio(key: float, ratio: float, convention: str = "additive") -> float:
    """Fill illuminance that produces `ratio`:1 against a key of illuminance `key`."""
    if convention == "additive":
        if ratio <= 1.0:
            raise ValueError("an additive ratio must be greater than 1 (1:1 needs no key)")
        return key / (ratio - 1.0)
    if convention == "source":
        if ratio <= 0.0:
            raise ValueError("ratio must be positive")
        return key / ratio
    raise ValueError("convention must be 'additive' or 'source'")


def fill_stops_for_ratio(ratio: float, convention: str = "additive") -> float:
    """Stops by which the fill sits under the key (a negative number) for a given ratio."""
    return factor_to_stops(fill_for_ratio(1.0, ratio, convention))


def ratio_report(key: float, fill: float) -> dict:
    """Both ratio conventions plus the stop differences for a key and fill reading."""
    additive = lighting_ratio(key, fill, "additive")
    source = lighting_ratio(key, fill, "source")
    return {
        "key": key,
        "fill": fill,
        "source_ratio": source,
        "additive_ratio": additive,
        "fill_stops_under_key": factor_to_stops(source) if source > 0 else float("inf"),
        "contrast_stops_key_side_to_shadow_side": factor_to_stops(additive),
    }


def inverse_square(value: float, distance_from: float, distance_to: float) -> float:
    """Illuminance from a small source after moving it from one distance to another."""
    if distance_from <= 0 or distance_to <= 0:
        raise ValueError("distances must be positive")
    return value * (distance_from / distance_to) ** 2


def distance_for_stop_change(distance: float, stops: float) -> float:
    """Distance at which a small source is `stops` brighter (positive) or darker (negative)."""
    return distance * 2.0 ** (-stops / 2.0)


def falloff_stops(distance: float, depth: float) -> float:
    """Stops lost across a subject `depth` deep whose near side is `distance` from a small source.

    Small numbers mean even light. A source at 1 m loses 2 stops over the next
    metre; at 4 m it loses 0.64 stops over the same metre.
    """
    if distance <= 0 or depth < 0:
        raise ValueError("distance must be positive and depth non-negative")
    return 2.0 * math.log2((distance + depth) / distance)


# --------------------------------------------------------------------------- exposure

def ev100(f_number: float, shutter_seconds: float, iso: float = 100.0) -> float:
    """Exposure value referred to ISO 100: log2(N^2 / t) - log2(ISO / 100)."""
    if f_number <= 0 or shutter_seconds <= 0 or iso <= 0:
        raise ValueError("f-number, shutter time and ISO must be positive")
    return math.log2(f_number * f_number / shutter_seconds) - math.log2(iso / 100.0)


def incident_lux_from_ev(ev: float, calibration: float = 250.0) -> float:
    """Illuminance an incident meter with constant C (flat receptor, default 250) equates with EV at ISO 100."""
    return calibration / 100.0 * 2.0 ** ev


def ev_from_incident_lux(lux: float, calibration: float = 250.0) -> float:
    if lux <= 0:
        raise ValueError("lux must be positive")
    return math.log2(lux * 100.0 / calibration)


def lux_to_blender_irradiance(lux: float) -> float:
    """Photometric illuminance to Blender W/m2 under the 683 lm/W convention (not a Blender-documented mapping)."""
    return lux / LUMINOUS_EFFICACY_LM_PER_W


def blender_exposure_for_ev100(ev: float, calibration: float = 250.0) -> float:
    """Colour-management exposure (stops) that renders a scene lit in real units as a camera at `ev` would.

    Assumes lights were converted with lux / 683 = W/m2 and that an incident
    meter reading should place an 18 % card at scene-linear 0.18. Then
    exposure = log2(pi * 683 * 100 / C) - EV, about 9.75 - EV for C = 250.
    """
    return math.log2(UNIT_IRRADIANCE * LUMINOUS_EFFICACY_LM_PER_W * 100.0 / calibration) - ev


def exposure_to_place(value: float, target: float) -> float:
    """Stops of exposure that move a scene-linear `value` to `target`."""
    if value <= 0 or target <= 0:
        raise ValueError("value and target must be positive")
    return math.log2(target / value)


def diffuse_radiance(irradiance: float, albedo: float = 1.0) -> float:
    """Scene-linear value of an ideal diffuse surface under `irradiance` (Blender W/m2)."""
    return albedo * irradiance / math.pi


def irradiance_for_stops(stops: float) -> float:
    """Irradiance that sits `stops` above (or below) unit exposure."""
    return UNIT_IRRADIANCE * stops_to_factor(stops)


# --------------------------------------------------------------------------- Blender light units

AREA_SHAPES = ("SQUARE", "RECTANGLE", "DISK", "ELLIPSE")
LIGHT_TYPES = ("POINT", "SPOT", "AREA", "SUN")


def area_of(shape: str, size_x: float, size_y: float | None = None) -> float:
    """Emitting area of a Blender area light. SQUARE and DISK ignore size_y."""
    shape = shape.upper()
    if shape not in AREA_SHAPES:
        raise ValueError(f"shape must be one of {AREA_SHAPES}")
    if shape in ("SQUARE", "DISK") or size_y is None:
        size_y = size_x
    if size_x <= 0 or size_y <= 0:
        raise ValueError("area light sizes must be positive")
    return size_x * size_y if shape in ("SQUARE", "RECTANGLE") else math.pi * size_x * size_y / 4.0


def spread_gain(spread_deg: float) -> float:
    """On-axis radiance multiplier of an area light whose Spread is below 180 degrees.

    Cycles keeps the total power constant and narrows the emission to
    max(0, 1 - tan(theta) / tan(spread / 2)), so the beam gets brighter on axis:
    4.66 x at 90 degrees, 10.74 x at 60 degrees (measured 10.74 in Blender 5.3.1).
    """
    if not 0.0 < spread_deg <= 180.0:
        raise ValueError("spread must be in (0, 180] degrees")
    if spread_deg >= 179.999:
        return 1.0
    half = math.radians(spread_deg) / 2.0
    integral = math.sin(half) ** 2 / 2.0 - (half / 2.0 - math.sin(2.0 * half) / 4.0) / math.tan(half)
    return 1.0 / (2.0 * integral)


def _spread_profile(tan_theta: float, spread_deg: float) -> float:
    if spread_deg >= 179.999:
        return 1.0
    return max(0.0, 1.0 - tan_theta / math.tan(math.radians(spread_deg) / 2.0)) * spread_gain(spread_deg)


def radiance_area(power: float, shape: str, size_x: float, size_y: float | None = None,
                  spread_deg: float = 180.0) -> float:
    """Radiance of an area light seen head-on, which is what a mirror reflects: P / (pi * A) times the spread gain."""
    return power / (math.pi * area_of(shape, size_x, size_y)) * spread_gain(spread_deg)


def radiance_sphere(power: float, radius: float) -> float:
    """Radiance of a point or spot light with Radius > 0: P / (4 * pi^2 * r^2)."""
    if radius <= 0:
        raise ValueError("radius must be positive; a zero-radius light has no finite radiance")
    return power / (4.0 * math.pi ** 2 * radius ** 2)


def emission_strength_for_area_power(power: float, area: float) -> float:
    """Emission shader Strength that makes a mesh of `area` match an area light of `power` watts."""
    if area <= 0:
        raise ValueError("area must be positive")
    return power / (math.pi * area)


def irradiance_point(power: float, distance: float, radius: float = 0.0) -> float:
    """Irradiance on a surface facing a point or spot light: P / (4 pi (d^2 + r^2)).

    A spot cone masks the light without concentrating it, so Spot Size does not
    appear here.
    """
    if distance <= 0:
        raise ValueError("distance must be positive")
    return power / (4.0 * math.pi * (distance * distance + radius * radius))


def irradiance_sun(strength: float, incidence_deg: float = 0.0) -> float:
    """Irradiance from a sun light: its Strength times the cosine of the angle of incidence."""
    return strength * max(0.0, math.cos(math.radians(incidence_deg)))


def _rect_form_factor(width: float, height: float, distance: float) -> float:
    """E / L on the axis of a Lambertian rectangle parallel to the receiver."""
    a, b = width / 2.0, height / 2.0
    ra, rb = math.hypot(a, distance), math.hypot(b, distance)
    return 2.0 * (a / ra * math.atan(b / ra) + b / rb * math.atan(a / rb))


def _numeric_form_factor(shape: str, size_x: float, size_y: float, distance: float,
                         spread_deg: float, steps: int = 96) -> float:
    """E / L(unspread) on the axis by midpoint quadrature, for ellipses and narrowed spread."""
    half_x, half_y = size_x / 2.0, size_y / 2.0
    elliptical = shape in ("DISK", "ELLIPSE")
    cell = (size_x / steps) * (size_y / steps)
    total = 0.0
    d2 = distance * distance
    for i in range(steps):
        x = -half_x + (i + 0.5) * size_x / steps
        for j in range(steps):
            y = -half_y + (j + 0.5) * size_y / steps
            if elliptical and (x / half_x) ** 2 + (y / half_y) ** 2 > 1.0:
                continue
            rho2 = x * x + y * y
            total += _spread_profile(math.sqrt(rho2) / distance, spread_deg) * d2 / (d2 + rho2) ** 2
    return total * cell


def irradiance_area(power: float, shape: str, size_x: float, size_y: float | None, distance: float,
                    spread_deg: float = 180.0) -> float:
    """Irradiance on the axis of an area light, on a surface facing it, at any distance.

    Far away this tends to P / (pi d^2), four times a point light of the same
    power. Close up a large source delivers less than that: the exact
    rectangle and disk form factors are used, and ellipses and Spread below
    180 degrees are integrated numerically.
    """
    shape = shape.upper()
    if distance <= 0:
        raise ValueError("distance must be positive")
    if shape in ("SQUARE", "DISK") or size_y is None:
        size_y = size_x
    radiance = power / (math.pi * area_of(shape, size_x, size_y))
    if spread_deg >= 179.999 and shape in ("SQUARE", "RECTANGLE"):
        return radiance * _rect_form_factor(size_x, size_y, distance)
    if spread_deg >= 179.999 and shape == "DISK":
        radius = size_x / 2.0
        return radiance * math.pi * radius * radius / (radius * radius + distance * distance)
    return radiance * _numeric_form_factor(shape, size_x, size_y, distance, spread_deg)


def irradiance_from_light(light_type: str, power: float, distance: float, *, shape: str = "SQUARE",
                          size_x: float = 0.0, size_y: float | None = None, radius: float = 0.0,
                          spread_deg: float = 180.0) -> float:
    """Irradiance at the subject from any Blender light type, on a surface facing the light."""
    light_type = light_type.upper()
    if light_type in ("POINT", "SPOT"):
        return irradiance_point(power, distance, radius)
    if light_type == "SUN":
        return irradiance_sun(power)
    if light_type == "AREA":
        return irradiance_area(power, shape, size_x, size_y, distance, spread_deg)
    raise ValueError(f"light type must be one of {LIGHT_TYPES}")


def power_for_irradiance(light_type: str, irradiance: float, distance: float, **geometry) -> float:
    """Power (W, or W/m2 for a sun) that delivers `irradiance` at the subject. Irradiance is linear in power."""
    if irradiance < 0:
        raise ValueError("irradiance must be non-negative")
    per_watt = irradiance_from_light(light_type, 1.0, distance, **geometry)
    return irradiance / per_watt


# Luminance-weighted irradiance (W/m2) on a card facing the sun under Blender 5.3.1's Sky Texture
# (Multiple Scattering, default air, aerosol and ozone, sun disc on, intensity 1), by sun elevation in degrees.
SKY_SUN_FACING_IRRADIANCE = (
    (1.0, 9.48), (3.0, 29.7), (5.0, 50.9), (10.0, 90.4), (15.0, 113.1), (20.0, 126.8),
    (30.0, 142.2), (45.0, 153.0), (60.0, 157.8), (75.0, 159.6), (90.0, 160.0),
)


def sky_native_irradiance(sun_elevation_deg: float) -> float:
    """Irradiance the default Sky Texture delivers to a sun-facing card at Background strength 1 (measured table)."""
    table = SKY_SUN_FACING_IRRADIANCE
    elevation = min(max(sun_elevation_deg, table[0][0]), table[-1][0])
    for (e0, v0), (e1, v1) in zip(table, table[1:]):
        if e0 <= elevation <= e1:
            mix = (elevation - e0) / (e1 - e0)
            return math.exp(math.log(v0) * (1.0 - mix) + math.log(v1) * mix)
    return table[-1][1]


def sky_strength_for_level(sun_elevation_deg: float, stops: float = 0.0) -> float:
    """Background strength that puts a sun-facing card `stops` from unit exposure under the default sky.

    About 0.02 at 45 degrees: the sky node outputs real-world radiance, roughly
    5.6 stops over a rig built around unit exposure.
    """
    return irradiance_for_stops(stops) / sky_native_irradiance(sun_elevation_deg)


def rotation_for_key(camera_bearing_deg: float, key_azimuth_deg: float, brightest_bearing_deg: float) -> float:
    """World Z rotation (degrees, counter-clockwise from above) that moves an environment's brightest
    direction to `key_azimuth_deg` relative to the camera (positive = camera right)."""
    rotation = camera_bearing_deg + key_azimuth_deg - brightest_bearing_deg
    return (rotation + 180.0) % 360.0 - 180.0


def dominant_direction(along: Sequence[float], against: Sequence[float]) -> tuple[Vec3 | None, float]:
    """Dominant light direction from six card readings: facing +X, +Y, +Z and facing -X, -Y, -Z.

    Opposite readings differ by exactly the net flux along that axis, so the
    three differences are the irradiance vector. Returns its direction (None
    when the light is even all round) and its length in the readings' unit.
    """
    vector = _sub(along, against)
    length = math.sqrt(sum(v * v for v in vector))
    if length <= 0.02 * max(*along, *against, 1e-12):
        return None, length
    return _normalize(vector), length


def region_stats(luma: Sequence[float], width: int, height: int, box: Sequence[float], clip: float = 16.0) -> dict:
    """Mean, peak and clipped share of a rectangle of a frame.

    `luma` holds one value per pixel, top row first; `box` is (x, y, width,
    height) in fractions of the frame from the top left.
    """
    x, y, w, h = box
    if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > 1.0 + 1e-6 or y + h > 1.0 + 1e-6:
        raise ValueError("a region is X Y W H in fractions of the frame and must lie inside it")
    x0, y0 = min(width - 1, int(x * width)), min(height - 1, int(y * height))
    x1 = min(width, max(x0 + 1, round((x + w) * width)))
    y1 = min(height, max(y0 + 1, round((y + h) * height)))
    values = [value for row in range(y0, y1) for value in luma[row * width + x0:row * width + x1]]
    mean = sum(values) / len(values)
    return {"box": list(box), "pixels": len(values), "mean": mean, "mean_stops": math.log2(mean) if mean > 0 else None,
            "peak": max(values), "clipped_percent": 100.0 * sum(v >= clip for v in values) / len(values)}


# --------------------------------------------------------------------------- softness and reflections

def angular_diameter_deg(size: float, distance: float) -> float:
    """Angle a source of the given width subtends at the subject. This, not physical size, sets softness."""
    if size < 0 or distance <= 0:
        raise ValueError("size must be non-negative and distance positive")
    return math.degrees(2.0 * math.atan(size / (2.0 * distance)))


def size_for_angular_diameter(angle_deg: float, distance: float) -> float:
    """Source width needed to subtend `angle_deg` from `distance`."""
    if not 0.0 <= angle_deg < 180.0:
        raise ValueError("angle must be in [0, 180) degrees")
    return 2.0 * distance * math.tan(math.radians(angle_deg) / 2.0)


def solid_angle_rect(width: float, height: float, distance: float) -> float:
    """Solid angle (sr) of a rectangle seen from a point on its axis."""
    return 4.0 * math.asin(width * height / math.sqrt((width ** 2 + 4.0 * distance ** 2) * (height ** 2 + 4.0 * distance ** 2)))


def solid_angle_disk(radius: float, distance: float) -> float:
    """Solid angle (sr) of a disk seen from a point on its axis."""
    return 2.0 * math.pi * (1.0 - distance / math.hypot(distance, radius))


def solid_angle_of(shape: str, size_x: float, size_y: float | None, distance: float) -> float:
    """Solid angle of a Blender area light shape seen from its axis (ellipses use the equal-area disk)."""
    shape = shape.upper()
    if shape in ("SQUARE", "DISK") or size_y is None:
        size_y = size_x
    if shape in ("SQUARE", "RECTANGLE"):
        return solid_angle_rect(size_x, size_y, distance)
    return solid_angle_disk(math.sqrt(size_x * size_y) / 2.0, distance)


def mirror_source_direction(face_azimuth_deg: float, face_elevation_deg: float,
                            camera_elevation_deg: float) -> tuple[float, float]:
    """Rig azimuth and elevation where a source must stand to show in a flat glossy face: r = 2(n.v)n - v.

    The face normal uses the rig convention (azimuth 0 = towards the camera,
    positive = camera right). Raises ValueError when the face is turned away.
    """
    def unit(azimuth, elevation):
        a, e = math.radians(azimuth), math.radians(elevation)
        return (math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e))
    normal, view = unit(face_azimuth_deg, face_elevation_deg), unit(0.0, camera_elevation_deg)
    facing = sum(n * v for n, v in zip(normal, view))
    if facing <= 0:
        raise ValueError("the face is turned away from the camera, so it reflects nothing into the lens")
    r = [2.0 * facing * n - v for n, v in zip(normal, view)]
    return math.degrees(math.atan2(r[1], r[0])), math.degrees(math.asin(max(-1.0, min(1.0, r[2]))))


def penumbra_width(light_size: float, light_to_occluder: float, occluder_to_receiver: float) -> float:
    """Width of the soft shadow edge: size * (occluder to receiver) / (light to occluder)."""
    if light_to_occluder <= 0:
        raise ValueError("light_to_occluder must be positive")
    return light_size * occluder_to_receiver / light_to_occluder


def softness_class(angular_deg: float) -> str:
    """Working label for a source by the angle it subtends at the subject."""
    if angular_deg < 3.0:
        return "hard"
    if angular_deg < 12.0:
        return "medium-hard"
    if angular_deg < 35.0:
        return "medium-soft"
    if angular_deg < 75.0:
        return "soft"
    return "wrap"


def fresnel_f0(ior: float) -> float:
    """Normal-incidence reflectance of a dielectric: ((n - 1) / (n + 1))^2. 0.04 for n = 1.5."""
    return ((ior - 1.0) / (ior + 1.0)) ** 2


def highlight_to_white_ratio(solid_angle_sr: float, reflectance: float = 0.04) -> float:
    """Mirror highlight of a source divided by a white diffuse card lit by the same source.

    The source's radiance is L; a smooth surface with reflectance F shows F * L
    and the white card shows L * omega / pi, so the ratio is F * pi / omega and
    depends only on how big the source looks. Values above about 16 clip in AgX
    when the card sits at 1.0.
    """
    if solid_angle_sr <= 0:
        raise ValueError("solid angle must be positive")
    return reflectance * math.pi / solid_angle_sr


# --------------------------------------------------------------------------- volumes

def transmittance(extinction: float, distance: float) -> float:
    """Beer-Lambert fraction of light that survives `distance` through a medium of the given extinction (1/m)."""
    if extinction < 0 or distance < 0:
        raise ValueError("extinction and distance must be non-negative")
    return math.exp(-extinction * distance)


def extinction_for_transmittance(target: float, distance: float) -> float:
    """Extinction (Principled Volume Density) that leaves `target` of the light after `distance`."""
    if not 0.0 < target <= 1.0 or distance <= 0:
        raise ValueError("target must be in (0, 1] and distance positive")
    return -math.log(target) / distance


def henyey_greenstein(cos_theta: float, g: float) -> float:
    """Henyey-Greenstein phase function (1/sr). theta = 0 is straight on, away from the light; g is Anisotropy."""
    if not -1.0 < g < 1.0:
        raise ValueError("anisotropy g must be in (-1, 1)")
    return (1.0 - g * g) / (4.0 * math.pi * (1.0 + g * g - 2.0 * g * cos_theta) ** 1.5)


def phase_gain(view_angle_deg: float, g: float) -> float:
    """Brightness of scattered light relative to isotropic haze.

    view_angle_deg is the angle between the light's travel direction and the
    direction towards the camera: 0 means the camera looks straight into the
    light (backlit haze), 180 means the light comes from behind the camera.
    """
    return henyey_greenstein(math.cos(math.radians(view_angle_deg)), g) * 4.0 * math.pi


# --------------------------------------------------------------------------- placement

def _sub(a: Sequence[float], b: Sequence[float]) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Sequence[float], b: Sequence[float]) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _normalize(v: Sequence[float]) -> Vec3:
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if length < 1e-12:
        raise ValueError("cannot normalise a zero-length vector")
    return (v[0] / length, v[1] / length, v[2] / length)


def distance_between(a: Sequence[float], b: Sequence[float]) -> float:
    return math.dist(a, b)


def camera_bearing(subject: Sequence[float], camera: Sequence[float]) -> float:
    """Horizontal bearing (radians, from +X towards +Y) of the camera as seen from the subject. Z is up."""
    dx, dy = camera[0] - subject[0], camera[1] - subject[1]
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return -math.pi / 2.0  # camera directly above or below: treat the front as -Y
    return math.atan2(dy, dx)


def orbit_position(center: Sequence[float], bearing_rad: float, azimuth_deg: float, elevation_deg: float,
                   distance: float) -> Vec3:
    """Position on a sphere around `center`.

    azimuth 0 is the camera's side of the subject; positive azimuth moves the
    light to camera right, negative to camera left, 180 is directly behind the
    subject. elevation is the angle above the horizon.
    """
    angle = bearing_rad + math.radians(azimuth_deg)
    elevation = math.radians(elevation_deg)
    horizontal = distance * math.cos(elevation)
    return (
        center[0] + horizontal * math.cos(angle),
        center[1] + horizontal * math.sin(angle),
        center[2] + distance * math.sin(elevation),
    )


def aim_matrix(position: Sequence[float], target: Sequence[float], up: Sequence[float] = (0.0, 0.0, 1.0),
               fallback_up: Sequence[float] = (0.0, 1.0, 0.0), roll_deg: float = 0.0
               ) -> tuple[Vec3, Vec3, Vec3]:
    """Rotation matrix (three rows) that points local -Z from `position` at `target` with local +Y towards `up`.

    This is the orientation Blender lights and cameras use. When the aim is
    vertical, `fallback_up` decides which way the top of the light faces.
    roll_deg rotates the light about its own aim axis.
    """
    z_axis = _normalize(_sub(position, target))
    reference = up if abs(sum(a * b for a, b in zip(z_axis, _normalize(up)))) < 0.9995 else fallback_up
    x_axis = _normalize(_cross(reference, z_axis))
    y_axis = _cross(z_axis, x_axis)
    if roll_deg:
        c, s = math.cos(math.radians(roll_deg)), math.sin(math.radians(roll_deg))
        x_axis, y_axis = (
            tuple(c * x + s * y for x, y in zip(x_axis, y_axis)),
            tuple(-s * x + c * y for x, y in zip(x_axis, y_axis)),
        )
    return (
        (x_axis[0], y_axis[0], z_axis[0]),
        (x_axis[1], y_axis[1], z_axis[1]),
        (x_axis[2], y_axis[2], z_axis[2]),
    )


def matrix_to_euler_xyz(matrix: Sequence[Sequence[float]]) -> Vec3:
    """Blender 'XYZ' Euler angles (radians) of a 3x3 rotation matrix given as rows."""
    cos_y = math.hypot(matrix[0][0], matrix[1][0])
    if cos_y > 1e-8:
        return (
            math.atan2(matrix[2][1], matrix[2][2]),
            math.atan2(-matrix[2][0], cos_y),
            math.atan2(matrix[1][0], matrix[0][0]),
        )
    return (math.atan2(-matrix[1][2], matrix[1][1]), math.atan2(-matrix[2][0], cos_y), 0.0)


def look_at_euler(position: Sequence[float], target: Sequence[float], up: Sequence[float] = (0.0, 0.0, 1.0),
                  fallback_up: Sequence[float] = (0.0, 1.0, 0.0), roll_deg: float = 0.0) -> Vec3:
    """Euler XYZ rotation (radians) for a Blender light or camera at `position` aimed at `target`."""
    return matrix_to_euler_xyz(aim_matrix(position, target, up, fallback_up, roll_deg))


def bounding_sphere(points: Iterable[Sequence[float]]) -> tuple[Vec3, float]:
    """Centre and radius of the axis-aligned bounding box of `points`, as a sphere around the box centre."""
    pts = list(points)
    if not pts:
        raise ValueError("no points given")
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    center = tuple((a + b) / 2.0 for a, b in zip(lo, hi))
    radius = max(math.dist(center, p) for p in pts)
    return center, radius  # type: ignore[return-value]
