# Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Render black | No camera set, lights linked to a missing collection, or world replaced with nothing and lights hidden | `light_link.py --list`; `meter_scene.py` shows which sources deliver light |
| "nothing to light" | Subject is hidden from render or is not geometry | Pass `--subject Name` |
| Rig huge, lights far away | Subject bounds include floor or walls | Pass `--subject` with the hero objects only |
| Lights inside the product | Very long thin subject; bounding sphere is large on one axis and small on another | Increase `distance` in the preset |
| Level wrong after moving a light | Power is fixed; level follows distance | Re-run the builder, or re-solve with `light_calc.py power` |
| Level wrong with a point light with radius | Soft Falloff off (P/(4πd²)) versus on (P/(4π(d²+r²))) | Turn Soft Falloff on |
| Meter reads odd levels for every light | It is reading the centre of the whole set: the lights were not placed by the builder | Pass `--subject` or `--at` |
| Background darker than its light level | Albedo: a 0.28 wall sits 1.8 stops under the light on it | Add -log2(albedo) stops to the background light |
| Kelvin has no visible effect | `use_temperature` off, or camera white balance equals the light | Enable it; check view settings |
| Everything orange or blue | White balance left from a `warm_cool` run | Re-apply a preset without `--keep-look`, or untick White Balance |
| Sky render white | Sky strength 1 | Strength about 0.02 at 45° sun, or exposure about -5.6 |
| Sun in Sky Texture at the wrong side | Rotation convention | In 5.3.1 rotation 0 is +Y, 90° is +X; the builder computes it from `sun_azimuth` |
| Daylight floor ends in a dark band | Camera sees below the horizon of the sky | Extend the floor (`backdrop.back`) |
| HDRI key on the wrong side | Image not rotated | `--hdri-key-azimuth`, or `--hdri-rotation` |
| Shafts missing | Light's volume visibility off, haze box not between, world volume with sun | Check `visible_volume_scatter`; use a box |
| Shafts are a grey veil | Haze deep or dense, camera across the sheets | Shallower haze, finer gobo, side-back source |
| Speckle in haze | Few samples on volume | More samples; see blender-cycles-rendering |
| Fireflies on glossy floor | Small intense source found by bounce rays | Enlarge source; disable glossy visibility; indirect clamp (default 10) |
| Two catchlights | Fill visible to glossy | `visible_glossy = False` |
| Flat glossy panel stays black | It mirrors the table or an unlit wall, whatever the key level | `light_calc.py mirror`; put a source there or tilt the face |
| Highlight clipped pinpoint | Solid angle too small | Larger source; the plan prints the multiple of key white |
| Script exits 0 after a Python error | Missing `--python-exit-code 1` | Add it before `--python` |
| Flags ignored | Passed before `--` | Script options go after `--` |
| EEVEE looks different | Soft shadows, volumes and bounce light are computed differently | Light in Cycles, or re-check levels in EEVEE; EEVEE was not tested here |
