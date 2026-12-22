<p align="center">
  <img src="assets/banner.svg" alt="Cinematic Lighting: Light a scene the way a cinematographer would, from Python" width="100%">
</p>

# Cinematic Lighting

> With this skill installed, Claude can plan, build, meter and review a lighting set-up in Blender, with levels in stops and every source accounted for.

[![Validate](https://github.com/cbevss/claude-cinematic-lighting/actions/workflows/validate.yml/badge.svg)](https://github.com/cbevss/claude-cinematic-lighting/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/cbevss/claude-cinematic-lighting?sort=semver)](https://github.com/cbevss/claude-cinematic-lighting/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-compatible-informational)](https://agentskills.io)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-skill-8A63D2)](https://code.claude.com/docs/en/skills)

The skill pairs a cinematographer's method (intent, key first, ratio by number, motivated sources) with tools that place rigs from the subject's size and the camera's direction. Light powers are solved from the level wanted at the subject, using formulas checked against Cycles renders.

A meter script then reads each source back from the scene, so "4:1" is something you can verify, and a frame reader checks clipping, background level and edge separation in the rendered EXR.

![Nine rig presets on the same still life](assets/previews/rig_comparison.jpg)

Every bundled preset on one procedural still life. Rendered by `scripts/compare_rigs.py` (Blender 5.3.1, Cycles CPU, 96 samples, denoised) and laid out by `scripts/contact_sheet.py`.

## What it does

- Builds nine rigs from JSON: three-point, single key, low key, rim and kicker, product softbox with linked sweep gradient, warm key with cool rim, volumetric shafts, daylight sky, environment only.
- Solves light power for a level in stops, for point, spot, area (any shape, with Spread) and sun.
- Sets fill to a key-to-fill ratio in either convention, and meters the result.
- Reads a rendered EXR for clipping, background level and edge separation, with pass or fail thresholds.
- Loads an `.hdr` or `.exr`, analyses it, rotates its brightest area to a chosen direction and scales it to a chosen level.
- Paints studio and simple sky environments, so tests need no downloaded HDRI.
- Edits light and shadow linking; assigns light groups for relighting in compositing.
- Calculates Kelvin to linear RGB, mired shifts and gel losses, falloff, softness, mirror placement for flat glossy faces, highlight brightness, EV and haze density.

## Use cases

- A product on a sweep looks flat or has pinpoint highlights.
- A commercial needs the same lighting across a wide and a close-up.
- An HDRI is in the scene but its key comes from the wrong side.
- A moody shot needs a measured low-key ratio and a readable outline.
- Shafts through a blind, without greying the whole frame.
- A review: which light is doing what, and how strong is it.

## Install

Requires [Claude Code](https://code.claude.com/docs/en/setup). The commands use the [`skills` CLI](https://github.com/vercel-labs/skills), which needs Node.js 22.20 or newer.

Every project on this machine:

```bash
npx skills add cbevss/claude-cinematic-lighting --agent claude-code --global --yes
```

One project (run in the project root):

```bash
npx skills add cbevss/claude-cinematic-lighting --agent claude-code --yes
```

Without Node.js, clone the repository into your skills folder under the skill's name:

```bash
git clone https://github.com/cbevss/claude-cinematic-lighting.git ~/.claude/skills/cinematic-lighting
```

On Windows PowerShell use `git clone https://github.com/cbevss/claude-cinematic-lighting.git "$HOME\.claude\skills\cinematic-lighting"`. For a single project, clone into `.claude/skills/cinematic-lighting` inside it.

Start a new Claude Code session, or run `/reload-skills`, then type `/cinematic-lighting`.

To update: `npx skills update cinematic-lighting --global`. To remove: `npx skills remove cinematic-lighting --global --agent claude-code`.

To install the whole collection, see [Cinematic Production Director](https://github.com/cbevss/claude-cinematic-production-director).

## Use

Claude loads the skill when a request is about lighting a 3D scene, or you can call it with `/cinematic-lighting`.

```text
Light the bottle in scene.blend as a clean product shot; the label must stay readable.
This render looks flat. Find out which light is responsible and fix the ratio.
Give me a low-key version at 8:1 with a rim that separates the product from black.
Rotate the HDRI so the key comes from camera left and check the level.
Add light shafts through a window blind without washing out the frame.
Warm practical, cool window: what Kelvin values and camera white balance?
Stop the rim light spilling onto the backdrop.
What power does a 1.2 x 0.8 m area light need 2 m from the subject?
```

## Example output

The same key at four ratios (`examples/intermediate/`):

![Ratio ladder 2:1, 4:1, 8:1, 16:1](assets/previews/ratio_ladder.jpg)

Rendered by `scripts/compare_rigs.py` with `examples/intermediate/ratio_ladder.json`, Blender 5.3.1.

One window environment turned to four directions:

![HDRI rotation sweep](assets/previews/hdri_rotation.jpg)

Painted by `scripts/make_environment.py`, rendered by `scripts/compare_rigs.py`, Blender 5.3.1.

A hero set-up held across two shots (`examples/advanced/`):

![Wide and close shot under the same lights](assets/previews/hero_two_shots.jpg)

Rendered by `examples/advanced/hero.py`, Blender 5.3.1.

The meter on a three-point rig built at 4:1:

```text
source          role           toward source  toward camera   (stops)
Back            back                   +0.50           none
Fill            fill                   -1.58          -1.80
Key             key                    -0.00          -0.46
(world)         environment            -6.00          -6.00
total toward camera +0.04 stops
key : fill = 3.00:1 (source), 4.00:1 (key+fill : fill)
```

## Compatibility

| Item | Status |
|---|---|
| Blender 5.3.1, Cycles CPU, Windows 11 | Tested |
| Calculators and planner, Python 3.13 | Tested |
| macOS and Linux | Documented, not tested |
| Blender 4.5 to 5.2 (`daylight_sky` needs 5.0), EEVEE, GPU | Conceptual |
| Blender 4.4 and older | Conceptual: the rig builder needs light properties added in 4.5 |

Details and version-sensitive features are in [references/compatibility.md](references/compatibility.md).

## Requirements

To use the guidance: Claude Code.

To run the scripts:

- Calculators, planner, environment generator: Python 3.10 or newer (tested 3.13), standard library only.
- Rig builder, meter, frame reader, linking, comparison: Blender (tested 5.3.1).
- Contact sheet: Pillow.
- Tests: `tests/requirements.txt`.

## Repository structure

```text
SKILL.md                 the working manual Claude loads
references/              units, workflows, advanced methods, troubleshooting, QC, compatibility, sources
scripts/
    lightcore.py         lighting maths
    light_calc.py        calculators
    rigplan.py           preset validation and placement
    make_environment.py  .hdr generator and analyser
    bpyrig.py            Blender bindings
    build_light_rig.py   apply a preset to a scene
    meter_scene.py       read each light in stops
    read_frame.py        levels, clipping and separation in a rendered EXR
    light_link.py        light and shadow linking
    compare_rigs.py      render variants
    contact_sheet.py     labelled sheet
    demo_subject.py      procedural still life
    validate.py          repository checks
templates/               rig presets, environment specs, lighting brief
examples/                basic, intermediate, advanced
tests/                   unit and integration tests
assets/previews/         renders made by the scripts above
```

## Testing and validation

```bash
python -m pip install -r tests/requirements.txt
python scripts/validate.py
python -m pytest tests -q
```

The tests cover the maths against known values and Cycles readings, preset validation and resolution, `.hdr` round trips, emitter direction and level, the command lines and the templates. Nine integration tests run in Blender: they build a rig and meter it, round-trip light linking, find the key of an environment, read a rendered frame and check each script's `--help`. They run when `blender` is on PATH or `BLENDER_CMD` is set, and skip otherwise. CI runs the validator and tests on Ubuntu without Blender.

Local result: 91 passed, 0 failed, 0 skipped (Python 3.13, pytest 9.2.0, Blender 5.3.1 supplied through `BLENDER_CMD`, Windows 11). The validator reports 0 errors and 0 warnings.

Not tested: EEVEE, GPU rendering, macOS, Linux outside CI, Blender older than 5.3.1, third-party HDRI files.

## Troubleshooting

- **The rig is enormous.** The subject bounds include the floor or walls. Pass `--subject` with the hero objects.
- **Script errors but exit code 0.** Add `--python-exit-code 1` before `--python`.
- **Sky render is white.** The Sky Texture is physically bright; use the preset, which scales it.
- **Shafts look like grey fog.** Use a shallower haze box, a finer gobo and a side-back source.
- **Colours shifted after a warm/cool run.** Camera white balance is still on; re-apply a preset or switch it off.

More in [references/troubleshooting.md](references/troubleshooting.md).

## FAQ

**Does it need HDRIs from the internet?** No. It generates test environments. You can pass your own.

**Will it replace my lights?** No. It adds a `CL_Rig` collection and reports other lights; `--hide-other-lights` hides them. It does replace the world and view settings unless you pass `--keep-world` and `--keep-look`; your own world stays in the file, unassigned.

**EEVEE?** Rigs can be created, but levels, linking and volumes were not checked there.

**Real photometric units?** Blender documents none. The exposure calculator uses a stated convention (lux / 683).

## Known limitations

- Placement uses the subject's bounding sphere; long or flat subjects need distances edited.
- Rigs are static; animation is described, not scripted.
- The meter reads at one point and hides scene geometry, so it does not report shadowing or bounce, and it ignores emissive meshes.
- The haze box assumes the camera and lamp positions of a subject-scale shot.
- The sky strength table is for default air, aerosol and ozone settings.
- Previews use a simple procedural still life, not a production asset.

## Related skills

- [realistic-reflections](https://github.com/cbevss/claude-realistic-reflections): reflection cards, flags and environment reflections on glossy surfaces.
- [volumetric-effects](https://github.com/cbevss/claude-volumetric-effects): fog and smoke volumes and their render cost.
- [photorealistic-materials](https://github.com/cbevss/claude-photorealistic-materials): the surfaces being lit.
- [blender-cycles-rendering](https://github.com/cbevss/claude-blender-cycles-rendering): sampling, denoising and passes.
- [cinematic-art-direction](https://github.com/cbevss/claude-cinematic-art-direction): mood and palette before lighting.
- [cinematic-colour-grading](https://github.com/cbevss/claude-cinematic-colour-grading): the final grade.

The whole collection: [Cinematic Production Director](https://github.com/cbevss/claude-cinematic-production-director).

## Contributing

Corrections with sources and tested examples are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

If this skill saves you time, a star helps other people find it.

## License

[MIT](LICENSE). No third-party assets are bundled; subjects and environments are generated by the code.
