# Basic: three-point at 4:1, then meter it

Demonstrates the builder on the procedural still life and checks the result with numbers.

Run from the repository root:

```bash
blender -b -t 4 --python-exit-code 1 --python scripts/build_light_rig.py -- --demo --preset three_point --key-fill-ratio 4 --save out/basic/lit.blend --render out/basic/three_point.png
blender -b -t 4 out/basic/lit.blend --python-exit-code 1 --python scripts/meter_scene.py -- --json out/basic/meter.json
```

Expected: the builder prints `key : fill = 3.00:1 (source method), 4.00:1 (key+fill : fill)`. The meter reads, toward each source, Key 0.00, Fill -1.58, Back +0.50 and the world -6.00 stops, and reports the same ratio. The "toward camera" column shows none for the back light, which cannot reach a surface facing the camera.

Change `--key-fill-ratio` to 2 or 8 and compare. Only the fill power changes.

Status: Tested with Blender 5.3.1, Cycles CPU, Windows 11.
