# Advanced techniques

## Design the highlight, not the lamp

On glossy work, decide what each surface should show: a long soft line down the cylinder, a gradient across a flat panel, nothing on the label. Then place a source where the mirror direction points. For a surface with normal n seen along view v (towards camera), the source must lie along r = 2(n·v)n - v; `light_calc.py mirror --face-azimuth A --face-elevation E --camera-elevation C` returns it as rig angles. An upright flat face seen from above always reflects the table, so tilt it back by more than half the camera elevation, or treat the table as the light. A cylinder shows a strip light as a vertical line; a narrower strip makes a narrower line, and moving it round moves the line. Reflection cards and gradient cards in detail belong to realistic-reflections.

## Negative fill

In a bright environment, ratio comes from taking light away: a black card (diffuse, albedo near 0, camera visibility off) on the shadow side. Meter before and after; in a studio with white walls it can be worth more than a stop.

## Light and shadow linking

`light_link.py` or `bpyrig.set_linking(obj, receivers, exclude_receivers, blockers, exclude_blockers)`.

- Receivers decide what is lit; blockers decide what casts this light's shadow.
- Only exclusions: everything else is included. Inclusions and exclusions: included minus excluded.
- The builder names its collections `CL_link_<light>_receiver` / `_blocker`.
- Typical uses: background light on the sweep only; edge lights kept off the backdrop; a catchlight on eyes alone; a product accent on a cap; a tabletop excluded from shadow casting by a fill.
- Linking works on lamps and emissive meshes in Cycles; EEVEE was not run here. Shadow linking costs extra rays. Keep the light tree on (default).
- A linked light still reflects only in its receivers. A highlight vanishing from a floor after linking is expected.

## Gobos and shafts

The builder makes `slats` or `grid` bars between a spot and the subject, invisible to camera and bounces.

- Bar pitch at the subject = gobo size / count × light distance / gobo distance.
- Shadow edge blur = light diameter × (gobo to receiver) / (light to gobo). Radius 0.03 subject radii keeps slats crisp; 0.3 melts them.
- Beams in air are sheets of light. They read when the camera looks nearly along the sheets, so horizontal slats want a side or side-back source (azimuth about 70–100°), not a source behind the subject.
- Haze depth along the view averages sheets together. In the bundled preset the haze is 4 subject radii deep; deepening it to 8 and thickening it (T 0.3 to 0.4) produced a flat grey veil in test renders instead of beams.
- Give only the shaft light volume visibility (`visible_volume_scatter`); hide fill from the volume or it greys the air.
- A world volume blocks sun lights completely (measured: card reads 0). Use a box.
- The rig sets volume bounces to 0: single scattering, faster, darker than multiple scattering in dense haze.

## Haze compensation

Haze between lamp and subject removes light. The planner raises each power by the loss along the path inside the box (`compensate`), so ratios survive adding atmosphere.

## Light groups for relighting in comp

Each rig light is assigned a light group (its `group`, default its role). Enable multilayer EXR output and the Combined passes per group appear; balancing them in compositing is additive and exact, apart from denoising. Changing position or size still needs a re-render.

## Animation

- Product turntable: rotate the product and hold lights and camera, so highlights travel across the form. Rotating the camera instead keeps highlights glued to the surface.
- Highlight sweep: keyframe a strip light's location on an arc (`lightcore.orbit_position`) and aim with `look_at_euler`; 30–60° of travel over 1.5–3 s.
- Keyframe `data.exposure` (stops) rather than `energy` for fades; it is linear in stops.
- Flicker: change level by under 0.3 stop with smooth noise; hard random values look like a fault.

## Matching a plate

Find the key direction from a shadow or catchlight, the softness from the shadow edge, the ratio from a neutral surface's lit and shaded sides, and the colour from a neutral object. Build with those four numbers, then compare a grey sphere and a chrome sphere rendered in place with the references if the plate has them.
