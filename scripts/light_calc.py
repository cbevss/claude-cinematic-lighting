#!/usr/bin/env python3
"""Lighting calculators: colour temperature, gels, ratios, falloff, softness, mirror placement, light power, exposure, haze.

Standard library only; no Blender needed. Every subcommand prints a short
table, or JSON with --json.

    python light_calc.py kelvin 3200 5600 6500
    python light_calc.py gel --from 3200 --to 5600
    python light_calc.py ratio --ratio 4
    python light_calc.py ratio --key 12.6 --fill 3.1
    python light_calc.py falloff --distance 1.5 --depth 0.6
    python light_calc.py softness --size 1.2 0.8 --distance 2
    python light_calc.py mirror --face-azimuth -20 --camera-elevation 8
    python light_calc.py power --type AREA --shape RECTANGLE --size 1.2 0.8 --distance 2 --stops 0
    python light_calc.py exposure --aperture 2.8 --shutter 1/50 --iso 800
    python light_calc.py haze --transmittance 0.7 --over 6 --anisotropy 0.6
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lightcore as lc  # noqa: E402


def _seconds(text: str) -> float:
    try:
        return float(Fraction(text))
    except (ValueError, ZeroDivisionError):
        raise argparse.ArgumentTypeError(f"{text!r} is not a shutter time; use 1/50 or 0.02") from None


def cmd_kelvin(args) -> dict:
    rows = []
    for kelvin in args.kelvin:
        rgb = lc.kelvin_to_rgb(kelvin)
        swatch = lc.kelvin_to_rgb(kelvin, normalize="max")
        row = {
            "kelvin": kelvin,
            "mired": lc.mired(kelvin),
            "rgb_linear_rec709_luminance_1": list(rgb),
            "rgb_linear_rec709_max_1": list(swatch),
            "hex_srgb": lc.rgb_to_hex(rgb),
            "blender_clamps": kelvin > lc.BLENDER_TEMPERATURE_CLAMP_K,
        }
        if args.camera:
            row["as_seen_at_camera_white_balance"] = list(lc.white_balanced_rgb(kelvin, args.camera))
            row["camera_kelvin"] = args.camera
        rows.append(row)
    return {"rows": rows}


def cmd_gel(args) -> dict:
    if args.gel:
        if args.source is None:
            raise ValueError("--gel needs --from, the colour temperature of the bare source")
        result = lc.apply_gel(args.source, args.gel)
        return {"source_kelvin": args.source, "gel": args.gel, "mired_shift": lc.gel_shift(args.gel),
                "result_kelvin": result, "transmission": lc.GEL_TRANSMISSION[args.gel],
                "stops_lost": lc.gel_loss_stops(args.gel)}
    if args.source is None or args.target is None:
        raise ValueError("give --from and --to, or --from and --gel")
    shift = lc.mired_shift(args.source, args.target)
    ranked = sorted(lc.GELS, key=lambda name: abs(lc.gel_shift(name) - shift))
    nearest = [{"gel": name, "mired_shift": lc.gel_shift(name), "result_kelvin": lc.apply_gel(args.source, name),
                "stops_lost": lc.gel_loss_stops(name)}
               for name in ranked[:3]]
    return {"source_kelvin": args.source, "target_kelvin": args.target, "mired_shift": shift,
            "direction": "warming (CTO family)" if shift > 0 else "cooling (CTB family)", "nearest_gels": nearest}


def cmd_ratio(args) -> dict:
    given = sum(value is not None for value in (args.ratio, args.fill_stops, args.fill))
    if given != 1:
        raise ValueError("give exactly one of --ratio, --fill-stops, or --key with --fill")
    key = args.key if args.key is not None else 1.0
    if args.ratio is not None:
        fill = lc.fill_for_ratio(key, args.ratio, args.convention)
    elif args.fill_stops is not None:
        fill = key * lc.stops_to_factor(-abs(args.fill_stops))
    else:
        fill = args.fill
    report = lc.ratio_report(key, fill)
    report["fill_as_fraction_of_key"] = fill / key
    return report


def cmd_falloff(args) -> dict:
    out = {"distance": args.distance}
    if args.depth is not None:
        out["depth"] = args.depth
        out["stops_lost_across_depth"] = lc.falloff_stops(args.distance, args.depth)
        out["far_side_as_fraction_of_near"] = lc.inverse_square(1.0, args.distance, args.distance + args.depth)
    if args.to is not None:
        factor = lc.inverse_square(1.0, args.distance, args.to)
        out.update({"to": args.to, "factor": factor, "stops": lc.factor_to_stops(factor)})
    if args.stops is not None:
        out.update({"stops_wanted": args.stops, "new_distance": lc.distance_for_stop_change(args.distance, args.stops)})
    if len(out) == 1:
        raise ValueError("give --depth, --to or --stops")
    out["note"] = "inverse-square holds when the source is small next to its distance; large close sources fall off more slowly"
    return out


def cmd_softness(args) -> dict:
    width = args.size[0]
    height = args.size[1] if len(args.size) > 1 else width
    shape = args.shape or ("RECTANGLE" if len(args.size) > 1 else "SQUARE")
    angle = lc.angular_diameter_deg(max(width, height), args.distance)
    omega = lc.solid_angle_of(shape, width, height, args.distance)
    out = {
        "shape": shape, "size": [width, height], "distance": args.distance,
        "angular_diameter_deg": angle,
        "angular_diameter_min_deg": lc.angular_diameter_deg(min(width, height), args.distance),
        "quality": lc.softness_class(angle),
        "solid_angle_sr": omega,
        "mirror_highlight_vs_white_card": lc.highlight_to_white_ratio(omega, 1.0),
        "dielectric_highlight_vs_white_card": lc.highlight_to_white_ratio(omega, lc.fresnel_f0(args.ior)),
        "sun_equivalents": angle / 0.53,
    }
    if args.shadow_gap is not None:
        occluder = args.distance if args.occluder_distance is None else args.occluder_distance
        out["penumbra_width"] = lc.penumbra_width(max(width, height), occluder, args.shadow_gap)
    return out


def cmd_mirror(args) -> dict:
    azimuth, elevation = lc.mirror_source_direction(args.face_azimuth, args.face_elevation, args.camera_elevation)
    out = {"source_azimuth_deg": azimuth, "source_elevation_deg": elevation}
    if elevation < 0:
        out["note"] = ("below the horizon: the face shows the table or floor, not a light; tilt the face back, "
                       "lower the camera or light the table")
    return out


def _geometry(args) -> dict:
    kind = args.type.upper()
    if kind == "AREA":
        if not args.size:
            raise ValueError("an AREA light needs --size")
        shape = (args.shape or ("RECTANGLE" if len(args.size) > 1 else "SQUARE")).upper()
        return {"shape": shape, "size_x": args.size[0], "size_y": args.size[1] if len(args.size) > 1 else None,
                "spread_deg": args.spread}
    if kind in ("POINT", "SPOT"):
        return {"radius": args.radius}
    return {}


def cmd_power(args) -> dict:
    kind = args.type.upper()
    geometry = _geometry(args)
    if args.power is not None:
        irradiance = lc.irradiance_from_light(kind, args.power, args.distance, **geometry)
        power = args.power
    else:
        irradiance = lc.irradiance_for_stops(args.stops)
        power = lc.power_for_irradiance(kind, irradiance, args.distance, **geometry)
    out = {
        "type": kind, "distance": args.distance, **{k: v for k, v in geometry.items() if v is not None},
        "power": power, "power_unit": "W/m2" if kind == "SUN" else "W",
        "irradiance_at_subject": irradiance,
        "stops_vs_unit_exposure": lc.factor_to_stops(irradiance / lc.UNIT_IRRADIANCE),
        "white_card_scene_linear": lc.diffuse_radiance(irradiance),
        "grey_card_scene_linear": lc.diffuse_radiance(irradiance, 0.18),
    }
    if kind == "AREA":
        out["far_field_estimate"] = power / (math.pi * args.distance ** 2)
        out["radiance_seen_in_mirror"] = lc.radiance_area(power, geometry["shape"], geometry["size_x"],
                                                          geometry["size_y"], geometry["spread_deg"])
    return out


def cmd_exposure(args) -> dict:
    ev = lc.ev100(args.aperture, args.shutter, args.iso)
    return {
        "aperture": args.aperture, "shutter_seconds": args.shutter, "iso": args.iso,
        "ev100": ev,
        "incident_lux_for_this_exposure": lc.incident_lux_from_ev(ev),
        "blender_view_exposure_stops": lc.blender_exposure_for_ev100(ev),
        "status": "Conceptual: assumes lights were entered as lux / 683 W/m2; Blender documents no photometric scale",
    }


def cmd_haze(args) -> dict:
    density = lc.extinction_for_transmittance(args.transmittance, args.over)
    out = {
        "density_per_metre": density, "transmittance": args.transmittance, "over": args.over,
        "anisotropy": args.anisotropy,
        "principled_volume": {"Density": density, "Anisotropy": args.anisotropy},
        "volume_scatter_white": {"Density": density, "Color": [1.0, 1.0, 1.0], "Anisotropy": args.anisotropy},
        "brightness_vs_isotropic": {
            "backlit_camera_faces_light_0deg": lc.phase_gain(0.0, args.anisotropy),
            "three_quarter_back_45deg": lc.phase_gain(45.0, args.anisotropy),
            "side_90deg": lc.phase_gain(90.0, args.anisotropy),
            "front_lit_180deg": lc.phase_gain(180.0, args.anisotropy),
        },
    }
    if args.light_distance is not None:
        lost = lc.transmittance(density, args.light_distance)
        out["light_to_subject"] = {"distance": args.light_distance, "transmittance": lost,
                                   "stops_lost": -lc.factor_to_stops(lost)}
    return out


def _print_table(name: str, result: dict) -> None:
    def fmt(value):
        if isinstance(value, float):
            return f"{value:.4f}".rstrip("0").rstrip(".") if abs(value) >= 1e-4 or value == 0 else f"{value:.3e}"
        if isinstance(value, (list, tuple)):
            return "[" + ", ".join(fmt(v) for v in value) + "]"
        return str(value)

    def walk(data: dict, indent: int) -> None:
        for key, value in data.items():
            if isinstance(value, dict):
                print(" " * indent + f"{key}:")
                walk(value, indent + 2)
            elif isinstance(value, list) and value and isinstance(value[0], dict):
                print(" " * indent + f"{key}:")
                for item in value:
                    print(" " * (indent + 2) + ", ".join(f"{k} {fmt(v)}" for k, v in item.items()))
            else:
                print(" " * indent + f"{key:<40}{fmt(value)}")

    if name == "kelvin":
        print(f"{'K':>7}  {'mired':>7}  {'linear Rec.709, luminance 1':<30}{'hex':<9}note")
        for row in result["rows"]:
            rgb = row["rgb_linear_rec709_luminance_1"]
            note = "above Blender's 12000 K clamp" if row["blender_clamps"] else ""
            print(f"{row['kelvin']:>7.0f}  {row['mired']:>7.1f}  "
                  f"{'(' + ', '.join(f'{c:.4f}' for c in rgb) + ')':<30}{row['hex_srgb']:<9}{note}")
            if "as_seen_at_camera_white_balance" in row:
                seen = row["as_seen_at_camera_white_balance"]
                print(f"{'':>18}reads as ({', '.join(f'{c:.4f}' for c in seen)}) with the camera at {row['camera_kelvin']:.0f} K")
        return
    walk(result, 0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Lighting calculators for the cinematic-lighting skill (no Blender needed).")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    commands = parser.add_subparsers(dest="command", required=True)

    kelvin = commands.add_parser("kelvin", help="colour temperature to linear Rec.709 RGB, hex and mired")
    kelvin.add_argument("kelvin", nargs="+", type=float, help="one or more temperatures, 1000 to 25000 K")
    kelvin.add_argument("--camera", type=float, default=None, help="also show how each reads at this camera white balance")
    kelvin.set_defaults(run=cmd_kelvin)

    gel = commands.add_parser("gel", help="mired shift between two temperatures, or the result of a named gel")
    gel.add_argument("--from", dest="source", type=float, help="colour temperature of the bare source")
    gel.add_argument("--to", dest="target", type=float, help="colour temperature wanted")
    gel.add_argument("--gel", choices=sorted(lc.GELS), help="named conversion gel to apply to --from")
    gel.set_defaults(run=cmd_gel)

    ratio = commands.add_parser("ratio", help="key-to-fill ratio in both conventions, and the fill level for a ratio")
    ratio.add_argument("--ratio", type=float, help="wanted ratio N for N:1")
    ratio.add_argument("--convention", choices=("additive", "source"), default="additive",
                       help="how --ratio is read: additive = (key+fill):fill, source = key:fill")
    ratio.add_argument("--fill-stops", type=float, help="fill level in stops under the key")
    ratio.add_argument("--key", type=float, help="key reading (any linear unit); default 1")
    ratio.add_argument("--fill", type=float, help="fill reading in the same unit as --key")
    ratio.set_defaults(run=cmd_ratio)

    falloff = commands.add_parser("falloff", help="inverse-square falloff: stops across a subject, or a new distance for a stop change")
    falloff.add_argument("--distance", type=float, required=True, help="light to near side of the subject")
    falloff.add_argument("--depth", type=float, help="depth of the subject or set")
    falloff.add_argument("--to", type=float, help="another distance to compare with")
    falloff.add_argument("--stops", type=float, help="stops wanted at the subject (+ brighter); returns the distance")
    falloff.set_defaults(run=cmd_falloff)

    soft = commands.add_parser("softness", help="apparent size, quality label, penumbra and highlight ratio of a source")
    soft.add_argument("--size", type=float, nargs="+", required=True, metavar="M", help="width, or width and height")
    soft.add_argument("--distance", type=float, required=True, help="light to subject")
    soft.add_argument("--shape", choices=[s.lower() for s in lc.AREA_SHAPES] + list(lc.AREA_SHAPES), default=None)
    soft.add_argument("--shadow-gap", type=float, help="distance from the shadow-casting edge to the surface it falls on")
    soft.add_argument("--occluder-distance", type=float, help="light to shadow-casting edge; default --distance")
    soft.add_argument("--ior", type=float, default=1.5, help="index of refraction for the dielectric highlight (default 1.5)")
    soft.set_defaults(run=cmd_softness)

    mirror = commands.add_parser("mirror", help="where a source must stand to appear in a flat glossy face")
    mirror.add_argument("--face-azimuth", type=float, default=0.0,
                        help="direction the face points; 0 = at the camera, positive = camera right")
    mirror.add_argument("--face-elevation", type=float, default=0.0, help="upward tilt of the face in degrees")
    mirror.add_argument("--camera-elevation", type=float, default=0.0,
                        help="camera height above the face as an angle in degrees")
    mirror.set_defaults(run=cmd_mirror)

    power = commands.add_parser("power", help="Blender light power for a level at the subject, or the level a power gives")
    power.add_argument("--type", required=True, choices=[t.lower() for t in lc.LIGHT_TYPES] + list(lc.LIGHT_TYPES))
    power.add_argument("--distance", type=float, default=1.0, help="light to subject (ignored for a sun)")
    power.add_argument("--stops", type=float, default=0.0, help="wanted level in stops; 0 puts a white card at 1.0")
    power.add_argument("--power", type=float, help="instead of --stops: report what this power delivers")
    power.add_argument("--shape", default=None, help="area light shape: square, rectangle, disk, ellipse")
    power.add_argument("--size", type=float, nargs="+", metavar="M", help="area light size, or width and height")
    power.add_argument("--spread", type=float, default=180.0, help="area light spread in degrees")
    power.add_argument("--radius", type=float, default=0.0, help="point or spot light radius")
    power.set_defaults(run=cmd_power)

    exposure = commands.add_parser("exposure", help="EV100 and matching illuminance from camera settings")
    exposure.add_argument("--aperture", type=float, required=True, help="f-number")
    exposure.add_argument("--shutter", type=_seconds, required=True, help="shutter time in seconds, such as 1/50")
    exposure.add_argument("--iso", type=float, default=100.0)
    exposure.set_defaults(run=cmd_exposure)

    haze = commands.add_parser("haze", help="volume density for a target transmittance, and how anisotropy shapes shafts")
    haze.add_argument("--transmittance", type=float, required=True, help="fraction of light left after --over metres")
    haze.add_argument("--over", type=float, required=True, help="distance in metres, usually the depth of the set")
    haze.add_argument("--anisotropy", type=float, default=0.0, help="Henyey-Greenstein g, -0.99 to 0.99")
    haze.add_argument("--light-distance", type=float, help="also report the light lost between a light and the subject")
    haze.set_defaults(run=cmd_haze)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.run(args)
    except ValueError as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _print_table(args.command, result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
