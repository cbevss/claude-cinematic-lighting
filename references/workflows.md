# Workflows

- [Glossy product on a sweep](#glossy-product-on-a-sweep)
- [Character or bust](#character-or-bust)
- [Motivated interior](#motivated-interior)
- [HDRI-led shot](#hdri-led-shot)
- [Dark background, edge-led](#dark-background-edge-led)
- [Several shots, one set-up](#several-shots-one-set-up)
- [Lighting an existing file](#lighting-an-existing-file)

Each assumes the camera is locked first. Lighting before the frame exists is wasted.

## Glossy product on a sweep

1. Camera, then `product_softbox` with `--subject` set to the product only.
2. Key off-axis until the main highlight sits just inside one edge of the front face, not on the label. Move it by azimuth and elevation in the preset. On a curved surface, moving the source 20° round the subject moves the highlight only to where the normal has turned 10°.
3. Strips at 115–135°: one highlight line down each edge. Make one side 0.5 stop weaker so the form is not symmetrical.
4. Overhead for the shoulder and cap. Drop it if the top is already brighter than the front.
5. Background: the sweep light is linked to the backdrop alone. For a high-key white, meter the sweep behind the product at +1 to +2 stops; for a gradient, keep it between -1 and +0.5.
6. Fill invisible to glossy rays.
7. Check: label readable, no clipped area on the label, both edges separated.

Decision: if the product colour must match a supplied swatch, use Khronos PBR Neutral, key at 0 stops, neutral 6500 K lights, no white balance change.

## Character or bust

1. `key_only`. Key 30–45° off the nose line, 25–40° up. Loop (small nose shadow) near 30°, Rembrandt (triangle of light on the far cheek) near 45–60°, split at 90°.
2. Light the far side of the face for a narrower, sculpted look (short lighting); the near side for a wider one (broad).
3. Fill near the lens axis, at eye level or slightly below, ratio 2:1 to 4:1.
4. Back or rim light 0 to +1 stop, high enough that the source stays out of frame.
5. Catchlight: each eye should show one, in the upper half. A source below eye line reads as uncanny unless motivated.

## Motivated interior

1. Name the motivation: window, lamp, screen. Its direction fixes the key azimuth within about 30°; cheat only within that.
2. Window as an area light just outside the opening, or the `window_side` environment if there is no set. Cool (6000–7500 K) against a warm room (2700–3400 K).
3. Practicals visible in frame: keep the lamp's own emission low enough not to clip, and add a hidden light (camera visibility off) to do the lighting.
4. Fill is the room bounce. With no set, a world at -3 to -5 stops.
5. Camera white balance between the two temperatures, nearer the key if skin matters.

## HDRI-led shot

1. `make_environment.py analyse file.hdr` for the brightest direction and level.
2. Choose where the key should come from, then `--hdri-key-azimuth -60` rotates the image so that its brightest area sits there.
3. `--hdri-stops 0` scales it to that level. `meter_scene.py` then confirms the direction as a rig azimuth and prints key side : shadow side, the ratio of an environment-only scene. A sun in an outdoor HDRI may carry most of the energy; a softbox studio image much less.
4. The camera sees the backplate colour by default, not the image. To show it, set the world's camera branch or composite a plate.
5. If the HDRI's softness is wrong for the shot, add one light and lower the HDRI to -2 to -4 stops as ambient.
6. Low-resolution or clipped HDRIs give soft, weak keys: peak/median under about 6 stops means no real sun in the file.

## Dark background, edge-led

1. `rim_kicker` or `low_key`. Start with all lights hidden but the rim.
2. Rim at 130–160°. Raise until the outline reads, typically +1 to +2 stops over key.
3. Watch spill: a rim at low elevation lights the floor. Link it away from the backdrop, or raise it.
4. Add the key last and keep it low (-1.5 stops overall in the preset).
5. Check the flare risk: a source in frame with camera visibility off still lights haze.

## Several shots, one set-up

1. Resolve the rig on the widest shot. Save the file.
2. For each new angle move only the camera. Never re-run the builder per shot: it would re-place every light relative to the new camera.
3. Permitted cheats for a close-up: add a catchlight or edge, move fill within a few degrees, flag the background. Keep key direction, ratio and colour.
4. Meter both and compare; keep key and ratio within 0.3 stop.
`examples/advanced/` runs this.

## Lighting an existing file

1. `light_link.py --list` and look at existing lights, world, view transform and exposure. Ask before replacing a designed world.
2. Run the builder with `--subject`, `--keep-world` if the world is part of the set, and `--hide-other-lights` or not on purpose.
3. A rig sized to a room-scale subject places lights outside walls. Light the hero object, or edit distances in the preset.
4. Copy the nearest preset and edit it: positive azimuth is camera right, so mirror a rig by changing the sign of every azimuth. Drop `backdrop`, pass `--no-backdrop`, and point `link.receivers` or `exclude_receivers` at the set's own wall or table. Aim a wall light with `aim` as [right, away, up] in subject radii.
5. The builder measures the subject's centre, not the obstacles: check that no lamp ends up under a table or behind a wall (`--plan-json` lists every location).
6. Save to a new file (`--save lit.blend`); leave the original. A world the builder replaces stays in the file under its own name.
