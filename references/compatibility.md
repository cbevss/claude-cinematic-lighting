# Compatibility

| Item | Version | Status |
|---|---|---|
| Rig builder, meter, frame reader, linking, comparison and hero scripts | Blender 5.3.1, Cycles CPU, Windows 11 | Tested |
| Calculators, planner, environment generator | Python 3.13, Windows 11 | Tested |
| Contact sheet | Pillow in Python 3.13 | Tested |
| Same scripts on macOS or Linux | | Documented, not tested |
| Unit tests on Ubuntu | | Documented, not tested (runs in CI) |
| Python 3.10 to 3.12 | | Conceptual |
| GPU rendering | | Conceptual; scripts set CPU |
| EEVEE | | Conceptual; levels and linking not checked |
| Blender 4.5 to 5.2 | | Conceptual, not run; `daylight_sky` needs 5.0 |
| Blender 4.2 LTS to 4.4 | | Conceptual: the builder would fail, see below |
| Blender 3.x | | Conceptual: not supported |

## Version-sensitive points

| Feature | Version note |
|---|---|
| Light Temperature, Exposure and Normalize | Added in Blender 4.5 (release notes). In 4.2 LTS use a Blackbody node or `color`, and set power directly; the builder would fail there |
| Light and shadow linking | Cycles from Blender 4.0 (release notes); EEVEE from 4.3 according to press coverage, not run here |
| Null-scattering volumes by default | Blender 5.0 (release notes); 4.x ray-marches with step settings, so haze noise and level differ |
| `World.use_nodes`, `Material.use_nodes` | 5.3.1 warns that they are expected to be removed in 6.0 |
| Sky Texture `MULTIPLE_SCATTERING` | New in 5.0, where the former Nishita model became `SINGLE_SCATTERING`; `daylight_sky` cannot run in 4.x. The measured strength table is for 5.3.1 defaults; other versions or sky models were not run |

## Measured in 5.3.1

- Point, spot, area (all shapes, Spread 60/90/180) and sun irradiance formulas.
- Sphere light: with Soft Falloff off, radius does not enter the falloff.
- `temperature_color` versus this skill's Kelvin conversion, and the 12000 K ceiling.
- Studio environment orientation and level through the Environment Texture node.
- Sky Texture sun direction (rotation 0 = +Y, 90° = +X) and sun-facing irradiance at several elevations.
- Volume transmittance; world volume blocking a sun.
- The six-axis world reading: see `meter_scene.py`.
- Mirror radiance of an area light; receiver and blocker linking.
- White balance at the light's temperature with tint 0 renders neutral.
- `.hdr` and `.exr` loading give the same analysis; light groups appear as `Combined_<group>` passes in multilayer EXR.
