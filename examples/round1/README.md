# Snowflake cinematic studies

These examples run offline. Use the installed Snowflake CLI and FFmpeg from the repository root.
The videos and Roblox preview files stay under the ignored `examples/round1/build` directory.
The block figure, trees and houses are the renderer's scale references. Snowflake builds the visible
effect layers from the YAML recipes. No external textures, recordings or Roblox uploads are needed to render.

## The Last Second II

![Clock shots](gallery/clock.jpg)

[Compare the early and final versions](gallery/clock_comparison.jpg) · [All 48 textures](gallery/last_second_v2_textures.jpg)

The first cut had a horizontal dial that nearly vanished in a low shot. At 5.8 s the new upright
escapement sits behind the actor. Its three rings assemble in unequal sections. The engraved marks,
lit bevels and serrated ends are baked by `rim_metal`. A drifting `ember_sky` mesh separates
the silhouetted gears from the sky. The orbit pulls up to reveal the second dial underfoot.

The hands and their glow snap on the same 14 beats. A small click precedes the low-mid knock,
metal, bell and rebound. The full score goes silent from 10.49 to 11.19 s, including reverb.
The strike lands at 11.36 s. The luminous blue fractures follow the assembled wheel's paths.
The early draft's flat glass walls obscured the impact. Removing them and reducing the ground
break keeps the character in view. The final particles fade before the effect ends.

```sh
snowflake bake last_second_v2 -C examples/round1
snowflake render last_second_v2 -C examples/round1 --video --fps 20 --jobs 5 -o examples/round1/build/last_second_v2/final
snowflake sound check last_second_v2 -C examples/round1
```

The opt-in `mix: {loudness: -14, phone: true}` rolls off deep bass, lifts the midrange and
rounds peaks before limiting. The previous template retains its original master.
On the 15-second stereo WAV, the fraction of summed channel FFT power below 80 Hz went from
68.45% to 14.26%. The 500–3500 Hz band went from 4.44% to 24.67%. The full-track integrated
level rose from −20.28 to −14.16 LUFS. These are offline measurements. Check the mix on
physical speakers and profile translucent surfaces before shipping.

## Eventide

![Black hole](gallery/eventide.jpg)

[Draft textures](gallery/singularity_textures.jpg) · [First revision](gallery/singularity_r1_textures.jpg) · [Final textures](gallery/eventide_textures.jpg)

```sh
snowflake scene my_orbit "A violet black hole opens above the caster and collapses." -C examples/round1
snowflake bake eventide -C examples/round1
snowflake render eventide -C examples/round1 --video --fps 20 --jobs 4
snowflake critic singularity -C examples/round1 --review examples/round1/review.json --fps 15 --jobs 4
snowflake critic singularity_r1 -C examples/round1 --review examples/round1/recheck.json --fps 15 --jobs 4
```

The planner uses English and Thai keywords for black holes, ice, fire, sword slashes and sky cuts.
Try `หลุมดำสีม่วง ไม่มีเสียง`, `slow golden fire` or `fast ice, no dust`.
Use `--draft` for the unreviewed version. Choose a fresh effect name for each new scene.

1. [First pass](gallery/pass_1.jpg) · [Review](review.json). The dark torso merged with the horizon.
   Raise the disk, widen the arcs, lift the fill light and hold the flare.
2. [Second pass](gallery/pass_2.jpg) · [Review](recheck.json). Pull back to keep the outer arc in frame.
   Cool the fill and shorten the flare as daylight returns.

Without a review, `critic` exports a sheet and measurements. Supply a JSON review or choose
`--model NAME` for an installed Ollama vision model on localhost. The latter requests a second
assessment after revising. Edits target named scene layers and the commands leave the source intact.
Look under `build/<effect>/reviews/round_NN` for MP4s, the revision, metrics and report.
The lower-center brightness measurement is only a rough proxy for actor visibility.

## Sky Seam

![Sky cut](gallery/sky_seam.jpg)

[Lighting comparison](gallery/sky_comparison.jpg) · [All five textures](gallery/sky_seam_textures.jpg)

```sh
snowflake scene my_rift "A sword slash splits the sky." -C examples/round1
snowflake bake sky_seam -C examples/round1
snowflake render sky_seam -C examples/round1 --video --fps 20 --jobs 3
```

Three planes open from hairlines at different depths. Each `rift` uses a separate noise
seed for the mineral veins. Lifting the shadows restored the actor at 1.7 s.
The parallax comes from camera motion. No ground geometry or collision changes.

To refresh the texture and review sheets, bake all five example effects, run both reviews
and execute `python examples/round1/gallery.py`. The gallery uses the first review directory of each input.
