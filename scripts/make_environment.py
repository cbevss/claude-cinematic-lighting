#!/usr/bin/env python3
"""Generate and analyse equirectangular lighting environments as Radiance .hdr files. Standard library only.

    python make_environment.py studio --spec ../templates/environments/softbox_studio.json --out studio.hdr
    python make_environment.py sky --sun-elevation 25 --sun-azimuth 40 --out sky.hdr
    python make_environment.py analyse studio.hdr --json

A studio spec places flat rectangular or elliptical emitters (softboxes, strips,
an overhead bank) on the sphere around the subject. Each emitter's level is
given in stops relative to unit exposure and is normalised numerically, so an
emitter at 0 stops lights a card facing it to scene-linear 1.0 when the world
Background strength is 1. `analyse` reads any Radiance .hdr and reports its
brightest direction and how much light it delivers, which is what you need to
rotate and scale an HDRI on purpose.

Image convention (verified against Blender 5.3.1's Environment Texture node):
the image centre faces +X, the left edge and right edge meet at -X, azimuth
increases to the left of the image (counter-clockwise seen from above), the top
row is straight up.
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lightcore as lc  # noqa: E402

SPEC_SCHEMA = "cinematic-lighting/environment/1"


class EnvironmentSpecError(ValueError):
    """Raised for an invalid environment spec or an unreadable .hdr file."""


# --------------------------------------------------------------------------- Radiance RGBE files

def float_to_rgbe(red: float, green: float, blue: float) -> tuple[int, int, int, int]:
    """Encode one linear RGB pixel as shared-exponent RGBE."""
    peak = max(red, green, blue)
    if peak < 1e-32:
        return (0, 0, 0, 0)
    mantissa, exponent = math.frexp(peak)
    scale = mantissa * 256.0 / peak
    values = [min(255, max(0, int(channel * scale))) for channel in (red, green, blue)]
    return (values[0], values[1], values[2], exponent + 128)


def rgbe_to_float(red: int, green: int, blue: int, exponent: int) -> tuple[float, float, float]:
    """Decode one RGBE pixel to linear RGB."""
    if exponent == 0:
        return (0.0, 0.0, 0.0)
    scale = math.ldexp(1.0, exponent - 136)
    return (red * scale, green * scale, blue * scale)


def _rle_channel(values: bytes) -> bytes:
    """Radiance 'new' run-length encoding of one channel of one scanline."""
    out = bytearray()
    index, count = 0, len(values)

    def run_length(start: int, limit: int) -> int:
        length = 1
        while start + length < count and length < limit and values[start + length] == values[start]:
            length += 1
        return length

    while index < count:
        run = run_length(index, 127)
        if run >= 4:
            out += bytes((128 + run, values[index]))
            index += run
            continue
        start = index
        index += run
        while index < count and index - start < 128 and run_length(index, 4) < 4:
            index += 1
        out.append(index - start)
        out += values[start:index]
    return bytes(out)


def write_hdr(path: str | Path, width: int, height: int, pixels, rle: bool = True) -> None:
    """Write linear RGB floats (row 0 = top, 3 values per pixel) as a Radiance .hdr file."""
    if width < 1 or height < 1 or len(pixels) != width * height * 3:
        raise EnvironmentSpecError("pixel buffer does not match width x height x 3")
    body = bytearray()
    use_rle = rle and 8 <= width < 32768
    for row in range(height):
        base = row * width * 3
        encoded = [float_to_rgbe(pixels[base + 3 * x], pixels[base + 3 * x + 1], pixels[base + 3 * x + 2])
                   for x in range(width)]
        if use_rle:
            body += bytes((2, 2, width >> 8, width & 255))
            for channel in range(4):
                body += _rle_channel(bytes(pixel[channel] for pixel in encoded))
        else:
            for pixel in encoded:
                body += bytes(pixel)
    header = f"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\nSOFTWARE=cinematic-lighting make_environment\n\n-Y {height} +X {width}\n"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header.encode("ascii") + bytes(body))


def read_hdr(path: str | Path) -> tuple[int, int, list[float]]:
    """Read a Radiance .hdr (flat or run-length encoded, -Y +X orientation). Returns width, height, RGB floats."""
    data = Path(path).read_bytes()
    if not data.startswith(b"#?"):
        raise EnvironmentSpecError(f"{path}: not a Radiance .hdr file (missing #? signature)")
    end = data.find(b"\n\n")
    if end < 0:
        raise EnvironmentSpecError(f"{path}: header is not terminated")
    if b"FORMAT=32-bit_rle_rgbe" not in data[:end]:
        raise EnvironmentSpecError(f"{path}: only FORMAT=32-bit_rle_rgbe is supported")
    line_end = data.find(b"\n", end + 2)
    parts = data[end + 2:line_end].split()
    if len(parts) != 4 or parts[0] != b"-Y" or parts[2] != b"+X":
        raise EnvironmentSpecError(f"{path}: unsupported orientation {data[end + 2:line_end]!r}; expected '-Y H +X W'")
    height, width = int(parts[1]), int(parts[3])
    cursor = line_end + 1
    pixels: list[float] = [0.0] * (width * height * 3)
    for row in range(height):
        if cursor + 4 > len(data):
            raise EnvironmentSpecError(f"{path}: file ends before row {row}")
        new_rle = (8 <= width < 32768 and data[cursor] == 2 and data[cursor + 1] == 2
                   and (data[cursor + 2] << 8 | data[cursor + 3]) == width)
        if new_rle:
            cursor += 4
            channels = []
            for _ in range(4):
                values = bytearray()
                while len(values) < width:
                    if cursor >= len(data):
                        raise EnvironmentSpecError(f"{path}: truncated run-length data in row {row}")
                    count = data[cursor]
                    cursor += 1
                    if count > 128:
                        values += bytes((data[cursor],)) * (count - 128)
                        cursor += 1
                    else:
                        values += data[cursor:cursor + count]
                        cursor += count
                if len(values) != width:
                    raise EnvironmentSpecError(f"{path}: run-length data overruns row {row}")
                channels.append(values)
            encoded = zip(*channels)
        else:
            raw = data[cursor:cursor + 4 * width]
            if len(raw) != 4 * width:
                raise EnvironmentSpecError(f"{path}: file ends inside row {row}")
            cursor += 4 * width
            encoded = struct.iter_unpack("4B", raw)
        base = row * width * 3
        for x, pixel in enumerate(encoded):
            pixels[base + 3 * x: base + 3 * x + 3] = rgbe_to_float(*pixel)
    return width, height, pixels


# --------------------------------------------------------------------------- mapping

def pixel_direction(x: int, y: int, width: int, height: int) -> tuple[float, float, float]:
    """Unit direction of pixel (x from the left, y from the top) in Blender's equirectangular mapping."""
    bearing = (0.5 - (x + 0.5) / width) * 2.0 * math.pi
    elevation = (0.5 - (y + 0.5) / height) * math.pi
    return (math.cos(elevation) * math.cos(bearing), math.cos(elevation) * math.sin(bearing), math.sin(elevation))


def direction_to_pixel(direction, width: int, height: int) -> tuple[float, float]:
    """Continuous pixel coordinates (x from the left, y from the top) of a direction."""
    dx, dy, dz = direction
    bearing = math.atan2(dy, dx)
    elevation = math.atan2(dz, math.hypot(dx, dy))
    return ((0.5 - bearing / (2.0 * math.pi)) * width - 0.5, (0.5 - elevation / math.pi) * height - 0.5)


def _direction(bearing_deg: float, elevation_deg: float) -> tuple[float, float, float]:
    bearing, elevation = math.radians(bearing_deg), math.radians(elevation_deg)
    return (math.cos(elevation) * math.cos(bearing), math.cos(elevation) * math.sin(bearing), math.sin(elevation))


def _row_solid_angles(width: int, height: int) -> list[float]:
    step = (math.pi / height) * (2.0 * math.pi / width)
    return [math.cos((0.5 - (y + 0.5) / height) * math.pi) * step for y in range(height)]


# --------------------------------------------------------------------------- generation

def _smoothstep(value: float) -> float:
    value = min(1.0, max(0.0, value))
    return value * value * (3.0 - 2.0 * value)


def emitter_frame(azimuth_deg: float, elevation_deg: float):
    """Centre direction of an emitter plus its right and up axes as seen from the subject."""
    center = _direction(azimuth_deg, elevation_deg)
    if abs(center[2]) > 0.9995:
        right = (0.0, 1.0, 0.0)  # camera right when the camera sits on +X
    else:
        right = lc._normalize(lc._cross(center, (0.0, 0.0, 1.0)))
    return center, right, lc._cross(right, center)


def _emitter_weights(emitter: dict, width: int, height: int) -> dict[int, float]:
    """Sparse map from pixel index to 0-1 coverage for one emitter (before radiance scaling)."""
    center, right, up = emitter_frame(emitter["azimuth"], emitter["elevation"])
    half_w = math.tan(math.radians(emitter["width"]) / 2.0)
    half_h = math.tan(math.radians(emitter["height"]) / 2.0)
    feather = float(emitter.get("feather", 0.0))
    gradient = float(emitter.get("gradient", 0.0))
    elliptical = emitter.get("shape", "rect") == "ellipse"
    weights: dict[int, float] = {}
    for y in range(height):
        for x in range(width):
            d = pixel_direction(x, y, width, height)
            facing = d[0] * center[0] + d[1] * center[1] + d[2] * center[2]
            if facing <= 1e-6:
                continue
            px = (d[0] * right[0] + d[1] * right[1] + d[2] * right[2]) / facing / half_w
            py = (d[0] * up[0] + d[1] * up[1] + d[2] * up[2]) / facing / half_h
            edge = math.hypot(px, py) if elliptical else max(abs(px), abs(py))
            if edge >= 1.0:
                continue
            weight = 1.0 if feather <= 0 else _smoothstep((1.0 - edge) / feather)
            if gradient:
                across = (px + 1.0) / 2.0 if gradient > 0 else (1.0 - px) / 2.0
                weight *= 1.0 - abs(gradient) * across
            if weight > 0.0:
                weights[y * width + x] = weight
    return weights


def validate_spec(spec: dict) -> list[str]:
    """Problems in a studio environment spec; an empty list means valid."""
    problems = []
    if not isinstance(spec, dict):
        return ["spec must be a JSON object"]
    if spec.get("schema", SPEC_SCHEMA) != SPEC_SCHEMA:
        problems.append(f"schema must be {SPEC_SCHEMA!r}")
    ambient = spec.get("ambient", {})
    if not isinstance(ambient, dict):
        problems.append("ambient must be an object")
    else:
        if "stops" in ambient and (not isinstance(ambient["stops"], (int, float)) or isinstance(ambient["stops"], bool)):
            problems.append("ambient.stops must be a number (level of the room relative to unit exposure)")
        for field in ("top", "bottom"):
            if field in ambient and (not isinstance(ambient[field], (int, float)) or ambient[field] < 0):
                problems.append(f"ambient.{field} must be a non-negative multiplier of the horizon level")
        if "kelvin" in ambient and not 1000 <= ambient["kelvin"] <= 25000:
            problems.append("ambient.kelvin must be between 1000 and 25000")
    emitters = spec.get("emitters", [])
    if not isinstance(emitters, list):
        return problems + ["emitters must be a list"]
    for index, emitter in enumerate(emitters):
        where = f"emitters[{index}]"
        if not isinstance(emitter, dict):
            problems.append(f"{where} must be an object")
            continue
        for field in ("azimuth", "elevation", "width", "height", "stops"):
            if not isinstance(emitter.get(field), (int, float)) or isinstance(emitter.get(field), bool):
                problems.append(f"{where}.{field} must be a number")
        if isinstance(emitter.get("elevation"), (int, float)) and not -90 <= emitter["elevation"] <= 90:
            problems.append(f"{where}.elevation must be between -90 and 90 degrees")
        for field in ("width", "height"):
            if isinstance(emitter.get(field), (int, float)) and not 0 < emitter[field] <= 170:
                problems.append(f"{where}.{field} must be an angle in (0, 170] degrees")
        if emitter.get("shape", "rect") not in ("rect", "ellipse"):
            problems.append(f"{where}.shape must be 'rect' or 'ellipse'")
        if "kelvin" in emitter and not 1000 <= emitter["kelvin"] <= 25000:
            problems.append(f"{where}.kelvin must be between 1000 and 25000")
        if "feather" in emitter and not 0 <= emitter["feather"] <= 1:
            problems.append(f"{where}.feather must be between 0 and 1")
        if "gradient" in emitter and not -1 <= emitter["gradient"] <= 1:
            problems.append(f"{where}.gradient must be between -1 and 1")
    return problems


def studio_environment(spec: dict, width: int = 512, height: int | None = None) -> tuple[int, int, list[float]]:
    """Rasterise a studio spec to linear RGB floats (row 0 = top).

    Emitter azimuths use the rig convention with the camera on +X: 0 is behind
    the camera, positive is camera right, 180 is behind the subject. Rotate the
    world by the camera bearing to line the image up with a real camera.
    """
    problems = validate_spec(spec)
    if problems:
        raise EnvironmentSpecError("invalid environment spec:\n  - " + "\n  - ".join(problems))
    height = height or width // 2
    if width < 16 or height < 8:
        raise EnvironmentSpecError("environment must be at least 16 x 8 pixels")
    ambient = spec.get("ambient", {})
    horizon = lc.stops_to_factor(ambient["stops"]) if "stops" in ambient else 0.0
    top = horizon * float(ambient.get("top", 1.0))
    bottom = horizon * float(ambient.get("bottom", 1.0))
    tint = lc.kelvin_to_rgb(ambient["kelvin"]) if "kelvin" in ambient else (1.0, 1.0, 1.0)
    pixels = [0.0] * (width * height * 3)
    for y in range(height):
        elevation = 0.5 - (y + 0.5) / height  # +0.5 at the zenith, -0.5 at the nadir
        mix = _smoothstep(abs(elevation) * 2.0)
        level = horizon + ((top if elevation > 0 else bottom) - horizon) * mix
        pixels[y * width * 3:(y + 1) * width * 3] = [level * tint[0], level * tint[1], level * tint[2]] * width
    row_omega = _row_solid_angles(width, height)
    for emitter in spec.get("emitters", []):
        weights = _emitter_weights(emitter, width, height)
        if not weights:
            raise EnvironmentSpecError(
                f"emitter at azimuth {emitter['azimuth']} covers no pixels at {width}x{height}; raise --width")
        center = _direction(emitter["azimuth"], emitter["elevation"])
        projected = 0.0
        for index, weight in weights.items():
            y, x = divmod(index, width)
            d = pixel_direction(x, y, width, height)
            projected += weight * max(0.0, d[0] * center[0] + d[1] * center[1] + d[2] * center[2]) * row_omega[y]
        radiance = lc.irradiance_for_stops(emitter["stops"]) / projected
        color = lc.kelvin_to_rgb(emitter.get("kelvin", 6500.0))
        for index, weight in weights.items():
            for channel in range(3):
                pixels[index * 3 + channel] += weight * radiance * color[channel]
    return width, height, pixels


def sky_environment(width: int = 512, height: int | None = None, sun_elevation: float = 30.0,
                    sun_azimuth: float = 45.0, sun_stops: float = 0.0, sun_diameter: float = 4.0,
                    sun_kelvin: float = 5200.0, sky_stops: float = -3.0, sky_kelvin: float = 12000.0,
                    ground_albedo: float = 0.2) -> tuple[int, int, list[float]]:
    """A simple analytic sky: blue-to-pale gradient dome, grey ground, and a sun disc.

    Not an atmospheric model; it exists so tests and examples have a daylight
    environment with a known key direction and a known sun-to-sky ratio. The sun
    disc is larger than the real 0.53 degrees so that it survives low resolutions.
    """
    height = height or width // 2
    zenith = lc.kelvin_to_rgb(sky_kelvin)
    pale = lc.kelvin_to_rgb(7000.0)
    sky_level = lc.stops_to_factor(sky_stops)  # radiance of a uniform dome giving that level on an upward card
    pixels = [0.0] * (width * height * 3)
    for y in range(height):
        elevation = (0.5 - (y + 0.5) / height) * math.pi
        if elevation >= 0:
            mix = _smoothstep(math.sin(elevation) ** 0.6)
            rgb = [sky_level * (pale[c] * (1.0 - mix) * 1.25 + zenith[c] * mix * 0.9) for c in range(3)]
        else:
            rgb = [sky_level * ground_albedo * 1.1] * 3
        pixels[y * width * 3:(y + 1) * width * 3] = rgb * width
    sun = {"azimuth": sun_azimuth, "elevation": sun_elevation, "width": sun_diameter, "height": sun_diameter,
           "stops": sun_stops, "kelvin": sun_kelvin, "shape": "ellipse", "feather": 0.15}
    _, _, sun_pixels = studio_environment({"emitters": [sun]}, width, height)
    return width, height, [a + b for a, b in zip(pixels, sun_pixels)]


# --------------------------------------------------------------------------- analysis

def analyse_environment(width: int, height: int, pixels) -> dict:
    """Light delivered by an equirectangular environment and where its key is.

    Returns luminance-weighted figures in the same units as the pixels:
    `irradiance_up` on an upward card, `irradiance_key_facing` on a card facing
    the key direction, the key direction itself (energy centroid of the pixels
    above half the peak), and the stops needed to bring the key-facing card to
    unit exposure (`strength_for_unit_exposure`).
    """
    if len(pixels) != width * height * 3:
        raise EnvironmentSpecError("pixel buffer does not match width x height x 3")
    row_omega = _row_solid_angles(width, height)
    luma = [lc.luminance(pixels[i:i + 3]) for i in range(0, len(pixels), 3)]
    peak = max(luma)
    if peak <= 0:
        raise EnvironmentSpecError("environment is black")
    total = up = 0.0
    centroid = [0.0, 0.0, 0.0]
    brightest_index = max(range(len(luma)), key=luma.__getitem__)
    for y in range(height):
        omega = row_omega[y]
        sin_elevation = math.sin((0.5 - (y + 0.5) / height) * math.pi)
        for x in range(width):
            value = luma[y * width + x]
            total += value * omega
            if sin_elevation > 0:
                up += value * sin_elevation * omega
            if value >= 0.5 * peak:
                d = pixel_direction(x, y, width, height)
                for axis in range(3):
                    centroid[axis] += d[axis] * value * omega
    if math.hypot(*centroid) < 1e-12:
        centroid = list(pixel_direction(brightest_index % width, brightest_index // width, width, height))
    key = lc._normalize(centroid)
    key_facing = 0.0
    for y in range(height):
        omega = row_omega[y]
        for x in range(width):
            d = pixel_direction(x, y, width, height)
            cosine = d[0] * key[0] + d[1] * key[1] + d[2] * key[2]
            if cosine > 0:
                key_facing += luma[y * width + x] * cosine * omega
    ordered = sorted(luma)
    median = ordered[len(ordered) // 2]
    return {
        "width": width, "height": height,
        "mean_radiance": total / (4.0 * math.pi),
        "peak_radiance": peak,
        "dynamic_range_stops": math.log2(peak / median) if median > 0 else None,
        "irradiance_up": up,
        "irradiance_key_facing": key_facing,
        "key_bearing_deg": math.degrees(math.atan2(key[1], key[0])),
        "key_elevation_deg": math.degrees(math.asin(max(-1.0, min(1.0, key[2])))),
        "stops_vs_unit_key_facing": math.log2(key_facing / lc.UNIT_IRRADIANCE),
        "strength_for_unit_exposure": lc.UNIT_IRRADIANCE / key_facing,
    }


def resample(width: int, height: int, pixels, new_width: int) -> tuple[int, int, list[float]]:
    """Box-downsample an environment to speed up analysis. Returns the input unchanged if already small."""
    if new_width >= width:
        return width, height, list(pixels)
    new_height = max(8, new_width // 2)
    out = [0.0] * (new_width * new_height * 3)
    counts = [0] * (new_width * new_height)
    for y in range(height):
        ny = min(new_height - 1, y * new_height // height)
        for x in range(width):
            nx = min(new_width - 1, x * new_width // width)
            target = (ny * new_width + nx) * 3
            source = (y * width + x) * 3
            out[target] += pixels[source]
            out[target + 1] += pixels[source + 1]
            out[target + 2] += pixels[source + 2]
            counts[ny * new_width + nx] += 1
    for index, count in enumerate(counts):
        if count:
            for channel in range(3):
                out[index * 3 + channel] /= count
    return new_width, new_height, out


# --------------------------------------------------------------------------- command line

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or analyse equirectangular .hdr lighting environments.")
    commands = parser.add_subparsers(dest="command", required=True)
    studio = commands.add_parser("studio", help="render a studio spec (softboxes, strips, overhead) to .hdr")
    studio.add_argument("--spec", type=Path, required=True, help="JSON environment spec, see templates/environments/")
    studio.add_argument("--out", type=Path, required=True, help="output .hdr path")
    studio.add_argument("--width", type=int, default=512, help="image width; height is half (default 512)")
    sky = commands.add_parser("sky", help="render a simple analytic daylight sky to .hdr")
    sky.add_argument("--out", type=Path, required=True)
    sky.add_argument("--width", type=int, default=512)
    sky.add_argument("--sun-elevation", type=float, default=30.0, help="degrees above the horizon")
    sky.add_argument("--sun-azimuth", type=float, default=45.0, help="degrees, 0 = behind the camera, positive = camera right")
    sky.add_argument("--sun-stops", type=float, default=0.0, help="sun level relative to unit exposure")
    sky.add_argument("--sky-stops", type=float, default=-3.0, help="skylight level relative to unit exposure")
    sky.add_argument("--sun-kelvin", type=float, default=5200.0)
    sky.add_argument("--sky-kelvin", type=float, default=12000.0)
    report = commands.add_parser("analyse", help="report the key direction and light level of a Radiance .hdr")
    report.add_argument("image", type=Path)
    report.add_argument("--json", action="store_true", help="print JSON instead of text")
    report.add_argument("--max-width", type=int, default=256, help="downsample wider images before analysing")
    args = parser.parse_args(argv)

    try:
        if args.command == "studio":
            try:
                spec = json.loads(args.spec.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as problem:
                raise EnvironmentSpecError(f"cannot read spec {args.spec}: {problem}") from None
            width, height, pixels = studio_environment(spec, args.width)
        elif args.command == "sky":
            width, height, pixels = sky_environment(
                args.width, None, args.sun_elevation, args.sun_azimuth, args.sun_stops,
                sun_kelvin=args.sun_kelvin, sky_stops=args.sky_stops, sky_kelvin=args.sky_kelvin)
        else:
            if not args.image.is_file():
                raise EnvironmentSpecError(f"{args.image}: file not found")
            width, height, pixels = resample(*read_hdr(args.image), args.max_width)
            info = analyse_environment(width, height, pixels)
            if args.json:
                print(json.dumps(info, indent=2, sort_keys=True))
            else:
                print(f"{args.image.name}: analysed at {width}x{height}")
                print(f"  key direction      bearing {info['key_bearing_deg']:+.1f} deg, elevation {info['key_elevation_deg']:+.1f} deg")
                print(f"  key-facing card    {info['irradiance_key_facing']:.3f} W/m2 "
                      f"({info['stops_vs_unit_key_facing']:+.2f} stops vs unit exposure)")
                print(f"  upward card        {info['irradiance_up']:.3f} W/m2")
                print(f"  strength for unit  {info['strength_for_unit_exposure']:.4f}")
                print(f"  peak / mean        {info['peak_radiance']:.3f} / {info['mean_radiance']:.4f}")
            return 0
        write_hdr(args.out, width, height, pixels)
        info = analyse_environment(*resample(width, height, pixels, 256))
        print(f"wrote {args.out} ({width}x{height}); key bearing {info['key_bearing_deg']:+.1f} deg, "
              f"elevation {info['key_elevation_deg']:+.1f} deg, key-facing card {info['stops_vs_unit_key_facing']:+.2f} stops")
        return 0
    except (EnvironmentSpecError, ValueError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
