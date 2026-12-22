---
name: cinematic-lighting
description: "Light 3D scenes from Python: three-point, product softbox and rim rigs, key-to-fill ratios, HDRI rotation, sky, volumetric shafts, Kelvin and gels, light linking, metering. Use for flat, harsh or unmotivated lighting, blown highlights, a product with no shape, or building a Blender light setup. Not for reflection cards (realistic-reflections), fog volumes (volumetric-effects), render samples (blender-cycles-rendering) or grading (cinematic-colour-grading)."
license: MIT
compatibility: "Calculators and planners need Python 3.10+ (standard library). Rig, meter and linking scripts need Blender (tested 5.3.1). The contact sheet needs Pillow."
metadata:
  author: cbevss
  version: "1.0.0"
  collection: cinematic-production-skills
  category: 3d-rendering
---

# Cinematic Lighting

Light a subject the way a cinematographer does: decide what the light must say, place one key, then add only what the frame still needs, and check levels with numbers instead of by eye alone. The core principle is that **every source has a job and a reason**. A light that cannot be named for either is removed.

## Settle first

Inspect before asking: the camera (rigs are placed relative to it), the subject's size, existing lights and world, view transform and exposure, the dominant materials.

Ask only what the scene and brief cannot answer:

1. What should the viewer feel and read first? This picks contrast and key direction.
2. Where would the light come from in the story (window, practical, studio sweep)?
3. Is the camera or subject moving, and are there other shots of the same set-up?
4. Delivery background: in-scene, plain, or alpha for compositing?

Matte subjects are lit by shading. Glossy subjects are lit by **what they reflect**: design source shape, size and position as visible objects.

## Choose the approach

| Need | Use | Avoid |
|---|---|---|
| Portrait-like shape, general narrative | `three_point` preset, ratio 2:1 to 4:1 | Equal key and fill; on-camera key |
| Glossy product, clean commercial | `product_softbox`: large key, strips, linked sweep gradient | Small hard sources (pinpoint clipped highlights) |
| Drama, premium, night | `low_key` (8:1) or `rim_kicker` | Lifting shadows with world light |
| One natural window or existing plate | HDRI or studio environment, rotated on purpose | Unrotated HDRI as whatever it happens to be |
| Exterior daylight | `daylight_sky` (Sky Texture, metered) | Sky at strength 1 (about 5.6 stops over) |
| Colour contrast | `warm_cool`: two temperatures, camera balanced between | Saturated RGB lamps on product colours |
| Visible beams | `volumetric_shafts`: gobo, side-back spot, shallow haze | World volume (it blocks sun lights) |

## Workflow

1. **Write the intent** (`templates/lighting_brief.yaml`): key direction, ratio, background level, colour, acceptance lines. Exit: a ratio and a key azimuth are written down.
2. **Plan without rendering.** `rigplan.py resolve` gives powers, apparent sizes, ratios and warnings for the subject size and camera. Exit: no unexplained warning.
3. **Key alone.** Build `key_only`, or the chosen rig with other lights hidden. Judge the shadow of the nose or label edge, the specular position, and the shadow direction on the floor. Exit: form reads with one light.
4. **Fill to the ratio.** Set it by number (`--key-fill-ratio`), not by dragging power. Exit: metered ratio within 0.3 stop of the brief.
5. **Separation.** Rim or kicker, or a lit background behind the dark edge and an unlit one behind the bright edge. Exit: silhouette reads in a greyscale thumbnail.
6. **Background and motivation.** Gradient, practical, gobo. Use light linking where physics would spill. Exit: background sits where the brief says, in stops.
7. **Reflections.** Trace every highlight to a source; hide fill from glossy rays. For a flat glossy face, `light_calc.py mirror` gives the azimuth and elevation a source needs to show in it. Exit: no highlight you cannot explain.
8. **Meter and render.** `meter_scene.py` for the sources, then render an `.exr` and run `read_frame.py` for clipping, background level and edge separation. Exit: the acceptance criteria below.

## Numbers to work from

- **Levels** are stops relative to the key at the subject. 0 stops = white card facing the source renders at scene-linear 1.0; 18 % grey at 0.18.
- **Ratio**, additive (key+fill):fill: 2:1 flat beauty, 3:1 to 4:1 natural, 8:1 dramatic, 16:1 and up for a shadow side that falls away. Fill stops under key = log2(ratio - 1): 3:1 is -1 stop, 4:1 is -1.58, 8:1 is -2.81.
- **Softness** is the angle the source subtends at the subject, 2·atan(width / 2·distance): under 3° hard, 3–12° medium-hard, 12–35° medium-soft, 35–75° soft. Moving a light closer softens it and increases falloff; scaling a whole rig changes neither.
- **Background**: level of a wall or sweep = light at its surface in stops + log2(albedo). A light at 0 stops on a 0.28 wall reads -1.8; on a 0.8 sweep, -0.3, and lower where it lands obliquely or off its aim point. The key and fill hit it too, so correct, render and read again rather than trusting one step.
- **Falloff** across depth d from distance D: 2·log2((D+d)/D) stops. To even out a set, move the light back; to isolate, move it in.
- **Blender power**: point/spot E = P / (4π(d²+r²)); large-distance area E ≈ P / (πd²), four times a point; sun strength is E itself. Halving Spread from 180° gains far more than a stop: 90° is 4.7×, 60° is 10.7× on axis.
- **Key direction** for product and face: 30–60° off camera, 25–45° up. Rim: 120–160° off camera.
- **Highlights** of a smooth dielectric read at about 0.04·π/Ω times key white (Ω = source solid angle, sr). Above about 16× they clip in AgX: enlarge the source.
- **Haze**: Density = -ln(T)/distance for transmittance T. Forward scatter (g 0.3–0.7) is brightest looking towards the light.

## Rules and reasons

- Set levels in stops and derive watts, because watts mean nothing without size and distance.
- Change contrast with the fill, never with exposure, which moves every level together.
- Do not move the rig when the camera moves to a new angle on the same set-up; continuity breaks. Resolve once on the widest shot, then only move the camera.
- Fill and background lights: glossy visibility off, unless their reflection is wanted. Otherwise they add a second catchlight.
- Set `use_soft_falloff` on point and spot lights with a radius. With it off, Cycles 5.3.1 renders P/(4πd²) and ignores the radius in the falloff.
- The Sky Texture outputs real-world radiance. Scale the world strength (about 0.02 at 45° sun) or lower exposure by about 5.6 stops, not both.
- Gels and Kelvin change hue only. Blender's temperature colour keeps luminance, so subtract a real filter's absorption yourself (full CTB: 1.5 stops).
- Light linking breaks physics deliberately. Note each link; unexplained links are the usual cause of "this light does nothing".
- A world volume blocks sun lights. Put haze in a box.
- Judge under the delivery view transform. AgX desaturates and rolls highlights; Standard clips at 1.0; use Khronos PBR Neutral when product colour must match a swatch.

## Failure, cause, fix

| Failure | Cause | Fix |
|---|---|---|
| Flat, no shape | Key near lens axis; fill or world too high | Key to 30–60°; ratio at least 3:1; lower world |
| Black-hole shadows | No fill and black world | Fill at log2(ratio-1) under key, or world at -6 stops |
| Pinpoint white highlights | Source too small (zero radius, tiny area) | Give radius or size; check the highlight figure in the plan |
| Product edge lost in background | Edge and background within 0.5 stop | Rim, or move background level 1.5 stops away |
| Double catchlights | Fill visible to glossy rays | `visible_glossy = False` |
| White sweep renders grey | Sweep shares the key and falls off | Dedicated linked background light; meter it at +1 to +2 stops |
| Shafts invisible or grey veil | Haze too deep, gobo too coarse, camera not along the sheets | Haze 4–6 subject radii deep, finer gobo, light at side-back |
| Fireflies | Small bright source seen in glossy bounce | Enlarge source; see blender-cycles-rendering for clamping |
| Light appears to do nothing | Stale linking, hidden collection, ray visibility | `light_link.py --list`; meter each light |

## Acceptance criteria

- Each light has a named job; removing it visibly changes the frame.
- Metered key : fill within 0.3 stop of the brief.
- Subject silhouette separates from the background by at least 1 stop along each edge that matters (`read_frame.py --pair`).
- No clipped area on anything that must be read (`read_frame.py --object Label --max-clipped 0`, or False Color).
- Highlights traceable to sources; no accidental second catchlight.
- Same rig positions across shots of one set-up.

## Scripts

Calculators and planning (no Blender):

```bash
python "${CLAUDE_SKILL_DIR}/scripts/light_calc.py" power --type AREA --size 1.2 0.8 --distance 2 --stops 0
python "${CLAUDE_SKILL_DIR}/scripts/light_calc.py" ratio --ratio 4
python "${CLAUDE_SKILL_DIR}/scripts/rigplan.py" resolve --preset three_point --subject-radius 0.2 --subject-center 0 0 0.14 --camera 0 -1.2 0.36
python "${CLAUDE_SKILL_DIR}/scripts/make_environment.py" studio --spec "${CLAUDE_SKILL_DIR}/templates/environments/window_side.json" --out window.hdr
python "${CLAUDE_SKILL_DIR}/scripts/make_environment.py" analyse window.hdr
```

`light_calc.py` subcommands: `kelvin`, `gel`, `ratio`, `falloff`, `softness`, `mirror`, `power`, `exposure`, `haze`.

In Blender (keep `--python-exit-code 1`):

```bash
blender -b -t 4 scene.blend --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/build_light_rig.py" -- --preset product_softbox --subject Bottle Cap --save lit.blend --render lit.exr
blender -b -t 4 lit.blend --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/meter_scene.py" -- --json meter.json
blender -b -t 4 lit.blend --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/read_frame.py" -- lit.exr --object Label --region edge 0.42 0.40 0.01 0.10 --region behind 0.38 0.40 0.02 0.10 --pair edge behind
blender -b -t 4 lit.blend --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/light_link.py" -- --light "Strip L" --exclude CL_backdrop --save lit.blend
blender -b -t 4 --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/compare_rigs.py" -- --out renders
python "${CLAUDE_SKILL_DIR}/scripts/contact_sheet.py" renders --out sheet.jpg
```

`build_light_rig.py` puts everything in the `CL_Rig` collection (re-running replaces it), replaces the world and view settings unless `--keep-world` / `--keep-look`, warns about other lights (`--hide-other-lights`), and accepts `--hdri file --hdri-key-azimuth -60 --hdri-stops 0`. Always pass `--subject` when the file has set geometry, or the rig is sized to the whole set. `--demo` builds a test still life. The rig is centred on that subject, and the meter reads there unless given `--at` or `--subject`. In an existing set use `--no-backdrop`; `link` entries in a preset then name the set's own objects (a wall, a desk). `light_link.py` replaces a light's links rather than adding to them, so pass the full list. `bpyrig.set_linking()` is importable for scripted linking.

## Read when

| File | Open when |
|---|---|
| `references/fundamentals.md` | Converting units, predicting a level, colour temperature or exposure questions |
| `references/workflows.md` | Lighting a product, a character, a window interior, an HDRI shot, or a multi-shot sequence |
| `references/advanced-techniques.md` | Shafts, gobos, gradients, linking, animation, light groups |
| `references/troubleshooting.md` | A render looks wrong and the table above is not enough |
| `references/quality-control.md` | Before calling a lighting set-up finished |
| `references/compatibility.md` | Blender other than 5.3, EEVEE, or what was actually tested |
| `references/sources.md` | Checking where a number comes from |
| `templates/rigs/` | Copying and editing a rig; angles are relative to the camera, sizes in subject radii |
| `templates/environments/` | Painting a softbox or window environment |
| `examples/basic/README.md` | First run and metering |
| `examples/intermediate/README.md` | Ratio ladder and HDRI rotation sweep |
| `examples/advanced/README.md` | Custom preset, linked lights, two shots from one rig |

## Related skills

- **realistic-reflections**: cards, flags, gradient strips on glossy surfaces. If absent, shape reflections with source size and position and glossy visibility.
- **volumetric-effects**: fog, mist, VDB, volume noise and cost. Here haze only serves shafts.
- **photorealistic-materials**: if a surface looks wrong under every rig, check the material.
- **blender-cycles-rendering**: sampling, denoising, clamping, passes. Here: preview settings only.
- **cinematic-art-direction**: mood and palette before lighting.
- **cinematic-colour-grading**: the grade. Do not fix lighting ratios there.

If a neighbour is not installed, say where the boundary is and continue with the basics.
