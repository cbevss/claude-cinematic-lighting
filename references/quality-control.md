# Quality control

Sign off on the delivery view transform, at delivery resolution, after denoising.

## Numbers

| Check | Accept | How |
|---|---|---|
| Key : fill | within 0.3 stop of brief | `meter_scene.py` |
| Key level | within 0.3 stop of plan | same, "toward source" |
| Background vs key | within 0.5 stop of brief | `read_frame.py --region` on the backdrop beside the subject |
| Edge separation | at least 1 stop between edge and background | `read_frame.py --region edge ... --region behind ... --pair edge behind --min-separation 1` |
| Clipping on must-read areas | none | `read_frame.py --object Label --max-clipped 0` (`--clip 16` for AgX, `--clip 1` for Standard), or no white in the False Color view |
| Deep shadow | detail where the brief wants it | values above about 0.003 scene-linear survive 8-bit delivery visibly |
| Continuity | key and ratio within 0.3 stop, same Kelvin across shots | meter each shot |

## Eye

- [ ] Greyscale thumbnail at 160 px wide: the hero reads first.
- [ ] Squint test: one dominant direction of light.
- [ ] Every shadow direction agrees with the key or a named source.
- [ ] One catchlight per eye or per primary glossy surface, unless designed otherwise.
- [ ] No highlight crosses a logo or legal text.
- [ ] Contact shadow present where the subject touches a surface.
- [ ] No light source visible in frame or reflection that the story cannot explain.
- [ ] Flip the image horizontally: imbalances show.

## File

- [ ] Rig collection named, stray test lights removed or hidden.
- [ ] Linking listed and intended (`light_link.py --list`).
- [ ] View transform, exposure and white balance recorded with the shot.
- [ ] HDRI packed or path relative; licence of any third-party HDRI recorded.
- [ ] Preview sampling settings replaced with delivery settings (blender-cycles-rendering).
