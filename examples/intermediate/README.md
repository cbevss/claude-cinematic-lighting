# Intermediate: a ratio ladder and an HDRI rotation sweep

Two decisions a commercial has to make before rendering: how much contrast, and where the environment's key sits.

Run from the repository root:

```bash
blender -b -t 4 --python-exit-code 1 --python scripts/compare_rigs.py -- --out out/ladder --variants examples/intermediate/ratio_ladder.json
python scripts/contact_sheet.py out/ladder --out out/ratio_ladder.jpg --columns 2

python scripts/make_environment.py studio --spec templates/environments/window_side.json --out out/window.hdr
blender -b -t 4 --python-exit-code 1 --python scripts/compare_rigs.py -- --out out/sweep --variants examples/intermediate/hdri_sweep.json
python scripts/contact_sheet.py out/sweep --out out/hdri_rotation.jpg --columns 2 --plain-labels
```

Expected:

- The ladder shows the same side key at 2:1, 4:1, 8:1 and 16:1. The shadow side of the matte sphere darkens; the lit side barely changes.
- `make_environment.py` reports a key bearing of about -65 degrees. The sweep turns that window to rig azimuths -110, -70, -30 and +45. Negative is camera left. Watch the chrome sphere to see where the window went.

The HDRI here is painted by this repository's code. Any `.hdr` or `.exr` panorama works with `--hdri`.

Status: Tested with Blender 5.3.1, Cycles CPU, Windows 11; contact sheet with Pillow.
