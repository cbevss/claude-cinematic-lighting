# Fundamentals

- [Levels and units](#levels-and-units)
- [Blender light power](#blender-light-power)
- [Ratios and stops](#ratios-and-stops)
- [Size, softness and falloff](#size-softness-and-falloff)
- [Glossy surfaces](#glossy-surfaces)
- [Colour temperature](#colour-temperature)
- [Exposure and view transform](#exposure-and-view-transform)
- [Haze](#haze)

"Measured" below means rendered with Cycles CPU in Blender 5.3.1 on a white diffuse card and compared with the formula in `scripts/lightcore.py`.

## Levels and units

A diffuse surface of albedo a receiving irradiance E (Blender's W/m²) renders at scene-linear a·E/π. So E = π puts a white card at 1.0 and an 18 % card at 0.18. This skill calls that 0 stops; every level is log2(E/π).

Set levels at the subject, then solve for power. Power on its own says nothing: the same 10 W is three stops apart at 1 m and at 2.8 m.

## Blender light power

| Light | Irradiance on a surface facing it | Agreement when measured |
|---|---|---|
| Point, spot (Soft Falloff on) | P / (4π(d² + r²)) | under 0.01 % |
| Point, spot (Soft Falloff off, r > 0) | P / (4πd²) | exact; radius ignored |
| Area, far | P / (πd²) | approaches from below |
| Area, rectangle at any distance | radiance × form factor | under 0.01 % (ellipse 0.06 %) |
| Sun | Strength × cos(incidence) | exact |

- Spot cone angle masks light without concentrating it: a 30° spot gives the same on-axis level as a point light.
- Area lights with Normalize on (default) keep total power when resized. Level at distance still changes a little, because a large close source delivers less than P/(πd²).
- **Spread** below 180° keeps power and narrows emission: 90° is 4.66×, 60° is 10.74× on axis. It behaves like a grid. Re-solve power after changing it.
- Radiance of an area light, which is what a mirror shows, is P/(πA). Of a sphere light, P/(4π²r²).
- A mesh emitter matches an area light with Emission Strength = P/(πA).

Solve a level: `python scripts/light_calc.py power --type AREA --size 1.2 0.8 --distance 2 --stops 0` (42.87 W; the far-field shortcut would have said 39.5 W and been 8 % low).

## Ratios and stops

Two conventions are in use, and they differ by the fill that also falls on the key side.

| Fill under key | source method, key : fill | additive method, (key+fill) : fill |
|---|---|---|
| 0 stops | 1:1 | 2:1 |
| 1 | 2:1 | 3:1 |
| 1.58 | 3:1 | 4:1 |
| 2 | 4:1 | 5:1 |
| 2.81 | 7:1 | 8:1 |
| 3 | 8:1 | 9:1 |

The American Society of Cinematographers definition is additive; with several fills, sum them. State which you mean. The scripts default to additive.

These are ratios of light on the subject, not of pixel values after a view transform. Meter in scene-linear (`meter_scene.py`).

## Size, softness and falloff

Softness of the shadow edge is set by the angle the source subtends at the subject: θ = 2·atan(w / 2d).

| θ | Reads as | Example |
|---|---|---|
| < 3° | hard | sun (0.53°), bare small fixture far away |
| 3–12° | medium-hard | small head with reflector |
| 12–35° | medium-soft | 1 m box at 2–4.5 m |
| 35–75° | soft | 1.2 m box at 1.2 m |
| > 75° | wrap | large bank or diffusion frame close in |

The bands are working labels, not a standard. Shadow edge width on a receiver is size × (occluder-to-receiver) / (light-to-occluder).

Falloff from a small source across depth d at distance D is 2·log2((D+d)/D) stops: 2 stops for D = d, 0.64 for D = 4d. Large close sources fall off more slowly.

Scaling rig and subject together preserves angles, so softness and ratios are unchanged; power scales with the square.

## Glossy surfaces

A smooth dielectric (IOR 1.5) reflects 4 % head-on: ((n-1)/(n+1))². Its highlight is 0.04·L, where L is the source radiance. A white card lit by that source shows L·Ω/π. The ratio, 0.04·π/Ω, depends only on the source's solid angle: a small source gives a brighter highlight for the same exposure. AgX clips about 6.5 stops above 18 % grey, near 16× the white card. Reflectance rises towards grazing angles, so strips placed behind the subject draw bright edges with little power on the diffuse side.

## Colour temperature

- `kelvin_to_rgb` gives linear Rec.709 at luminance 1, from the Planckian locus (Kim et al. 2002 above 1667 K, Krystek 1985 below; within 0.0006 in xy of direct integration over the CIE 1931 observer). It matches Blender's `Light.temperature_color` within 0.006 per channel, 1900–12000 K.
- Blender accepts 800–20000 K, but the colour stops changing above 12000 K.
- Compare colour differences in mired (10⁶/K). A filter's mired shift is roughly constant across sources: positive warms (CTO), negative cools (CTB).

Rosco Cinegel values used by `light_calc.py gel`:

| Gel | Converts | Mired | Transmission | Stops lost |
|---|---|---|---|---|
| Full CTB | 3200 → 5500 K | -131 | 36 % | 1.47 |
| 1/2 CTB | 3200 → 4100 K | -69 | 52 % | 0.94 |
| 1/4 CTB | 3200 → 3500 K | -27 | 74 % | 0.43 |
| Full CTO | 5500 → 2900 K | +163 | 47 % | 1.09 |
| 1/2 CTO | 5500 → 3800 K | +81 | 73 % | 0.45 |
| 1/4 CTO | 5500 → 4500 K | +40 | 81 % | 0.30 |

Camera white balance: in Blender use the view settings' White Balance. With temperature set to the light's Kelvin and tint 0, a Planckian light renders close to neutral; the default tint of 10 is meant for daylight. The rig builder writes tint 0. For warm/cool contrast, balance between the two sources (3200 and 7500 K balanced at about 4400 K, the middle in mired).

## Exposure and view transform

- EV100 = log2(N²/t) - log2(ISO/100).
- Incident meter, flat receptor, C = 250: E(lux) = 2.5 × 2^EV100.
- Blender documents no photometric scale. If you choose W/m² = lux/683, view exposure ≈ 9.75 - EV100. Treat this as a convention of this skill (`light_calc.py exposure`), not a Blender fact.
- AgX: highlight roll-off and desaturation, 16.5 stops of range. Khronos PBR Neutral: keeps base colours close to their sRGB values under grey light, meant for product work. Standard: no tone mapping, clips at 1.0. False Color shows clipping and placement. Filmic is deprecated.

## Haze

Beer–Lambert: transmittance T = exp(-σ·x), so Density σ = -ln(T)/x. Measured: Principled Volume (white) and Volume Scatter (white) at Density 0.3 over 2 m pass 0.549, matching exp(-0.6).

Henyey–Greenstein phase, θ measured from the light's travel direction: p = (1-g²) / (4π(1+g²-2g·cosθ)^1.5). Relative to isotropic at g = 0.5: 6.0 looking into the light, 0.54 from the side, 0.22 with the light behind the camera.
