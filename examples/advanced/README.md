# Advanced: a hero set-up with linked lights, held across two shots

A fictional drinks bottle lit the way a short commercial would: `hero_rig.json` has a warm soft key (4300 K), two cool gridded edge strips (7500 K) kept off the sweep by light linking, a soft top, a fill hidden from reflections, a gradient on the sweep from a light linked to the sweep alone, a small accent linked to the cap alone, and the camera balanced at 5000 K.

`hero.py` resolves the rig once, renders the wide, then moves only the camera for the close shot, so key direction, ratio and colour cannot drift between cuts. It ends by metering every source.

Run from the repository root:

```bash
blender -b -t 4 --python-exit-code 1 --python examples/advanced/hero.py -- --out out/hero
python scripts/contact_sheet.py out/hero --out out/hero_two_shots.jpg --columns 2 --plain-labels
```

Outputs in `out/hero/`: two PNGs, `plan.json`, `meter.json`, `hero.blend`.

Expected: key : fill is 5.00:1 (key+fill : fill) both in the plan and from the meter. `Sweep glow` reads none because it is linked to the sweep alone. `Cap accent` reports what it delivers at the metering point, since it is linked to part of the subject.

Status: Tested with Blender 5.3.1, Cycles CPU, Windows 11; contact sheet with Pillow.
