# Handoff

For whoever continues this work, human or AI. Update this file at the end of every work session: replace what is out of
date instead of adding a log. Everything needed to continue is in this repository.

Last updated: 2026-12-29, version 0.10.2.

## What this is

Snowflake is a command-line VFX compiler for Roblox: an effect is a YAML file, and `snowflake bake` turns it into
textures, meshes and Luau. It is for developers and for AI agents. The owner wants commands that an agent can use without
guessing: `--json`, stable error codes, the same output for the same input. `README.md` shows how to use it.

## Round 1 — offline scene tools

### 1. Short prompts — เสร็จ (black hole acceptance case)

CLI 0.10.2, src/snowflake_vfx/{scene,cli}.py, tests/test_scene.py. From repo root run
`snowflake scene my_orbit "A violet black hole opens above the caster and collapses." -C examples/round1`
(use a fresh name for another run), then `snowflake bake my_orbit -C examples/round1` and
`snowflake render my_orbit -C examples/round1 --video --jobs 4`. The editable example has 12 layers,
5 textures, 4 meshes and zero bake warnings. Six tests passed in tests/test_scene.py.
This is a deterministic English/Thai vocabulary for black hole, ice, fire and slash, not unrestricted NLP.
No Studio test or upload. Commit d50d01d. Next extend intent matching after the owner reviews Eventide.

### 2. Frame critic — บางส่วน

src/snowflake_vfx/{critic,cli,scene}.py, tests/test_critic.py, examples/round1/{review,recheck}.json.
Run `snowflake critic singularity -C examples/round1 --review examples/round1/review.json --fps 15 --jobs 5`
and repeat with singularity_r1 and recheck.json. Each pass saves the MP4, frames, observations, edits,
revised YAML and measured before/after under build/<name>/reviews/round_NN. Two passes completed.
At 3.13 s the arc now clears the frame, the caster is clearer and the flare fades sooner.
The reviewed settings are the black hole default (use --draft to reproduce the initial prompt example).
Ten tests passed across tests/test_scene.py and tests/test_critic.py. No Studio test or upload. Commit d50d01d.
Codex reviewed the frames. The --model path requires an installed Ollama vision model and has not been
tested with real local inference here. A mocked Ollama response exercised both rounds with real encoded video.
Center brightness is a proxy for visibility. Next verify a local vision model and expand the named edits.

### 3. Clock, sky cut and phone audio — เสร็จ (offline acceptance)

Commit d50d01d. Open [the local gallery](examples/round1/index.html) after rendering. The repository keeps
the comparison frames and texture contact sheets. Rebuild MP4s and WAVs with the [recipes](examples/round1/README.md).
The new examples/round1/effects/last_second_v2.sfx.yaml leaves the approved ice_combo and original last_second
templates intact. Added an upright escapement, 18 broken gold sections across both assemblies, blue fracture
overlays, a moving cloud bank, floating basalt, smoke and sparks. The second hand and glow follow 14 accelerating
hits. The initial shatter walls hid the actor, so the final version separates the upright bands and breaks the floor.
The sky_seam example opens three independently textured cuts at different depths. No runtime pit or terrain edit.
Files include src/snowflake_vfx/{symbols,textures,spec,compiler,sounds,scene}.py, tests/test_round1.py and
examples/round1/{gallery.py,index.html,README.md,gallery/}. Generated entirely with Snowflake.

- `snowflake bake last_second_v2 -C examples/round1` produced 170 meshes, 11,820 triangles, 48 textures.
  One warning remains, SF304 high translucent area (34,101 square studs, reduced from 57,012).
- `snowflake render last_second_v2 -C examples/round1 --video --fps 20 --jobs 5 -o examples/round1/build/last_second_v2/final`
  produced a 15 s, 300-frame 720p MP4 with AAC. Eight workers ran out of memory while testing in parallel.
  Use OPENBLAS_NUM_THREADS=1 and fewer workers on this laptop. FFmpeg decoded all three final clips.
- `snowflake sound render last_second_v2 -C examples/round1` produced the same WAV as the video master.
  −14.16 LUFS, −1.0 dBTP, no clipping. The peak 400 ms window has 6.0 times the energy of the strongest
  window outside the climax. Silence from 10.49 through 11.19 s. FFmpeg ebur128 independently read −14.2 LUFS.
- `python examples/round1/gallery.py` refreshed all five texture sheets and both black-hole comparisons.
- With .venv/Scripts on PATH (Lune 0.11.0), `python -m pytest -q -n 3 -rs` passed all 369 tests.
  `ruff check .` passed. No Studio test, device test or Roblox upload. Next review the look with the owner,
  then check the actor lighting and frame time on target hardware. Round 2 and Round 3 remain ยังไม่ทำ.

## Torn portal (branch `torn-portal`)

A torn opening with a night behind it, a pit in the floor and spikes that grab a target. It is a separate effect, not a
part of the world cut. `examples/torn_portal/make_effect.py` writes the template; change that file, not the YAML.

- `look.py` draws it with the camera of the approved offline test, `compare.py` measures how far two versions are apart
  at PC and phone size, `texture_sheet.py` draws all its textures. Start one process alone first, so that the texture
  cache is filled, and use two at most: more ran out of memory here.
- Meshes come from `strands.py`, textures from `torn.py`. Everything is baked. While it plays, Roblox moves, scales and
  fades parts, plus one exception: the 6 window layers recalculate 192 UV points per frame from the camera.
- 4,487 triangles, 37 meshes (41 parts), 15 textures, 1.95 MiB of texture memory (0.49 on mobile quality), 8 see-through mesh
  layers, at most 23 particles. These are counted from the build, not measured in Roblox.
- Smaller textures were kept only where the picture hardly changed. A smaller rim texture, smaller pit walls and fewer
  sides on tubes, spikes and horns changed it visibly and were undone.
- It is 1.5 times the offline test, whose figures were too small, so the night lies 2.7, 9 and 24 studs behind the opening.
- The spikes are 40 in 8 meshes, not 70. They go to a fixed place beside the caster; they do not follow a target.
- The light on the floor and on characters is a live `PointLight`. There is no sound.
- `window` is the code of branch `world-cut` (there f07f540), without its `stepped` option.
- Merging with `world-cut` conflicts in 7 files. Keep both sides: both add names to the same lists in `spec.py` and
  `textures.py`, files to `cache.py`, and fields to scale in `project.py`. In `compiler.py` keep `window_size`, which also
  measures polygons. In `render.py` keep both its `plate` and `preview.target`. Git does not warn about one more: `symbols.py`
  (from `main`) and `abyss.py` (from `world-cut`) both register a texture named `rift`, and the one imported last silently
  replaces the other. Rename one, and its uses in the effects and `scene.py`.
- Not made: versions by distance or device. It would need several baked variants per layer, a choice of variant in the
  runtime with some slack so that it does not flicker, and measurements on real devices to set the limits.
- Tests on 2026-12-29: 393 of 394 passed in one full run (`-n 2`). The other one, the wear script test, split its log at every
  dash and so failed in any folder with a dash in its name; it passes since the test was corrected. `ruff check .` passes.
- Next: look at it in Studio (sorting of the see-through layers, the shift of the windows) and run `snowflake profile`.

## State

| Part | State |
| --- | --- |
| Bake, validate, inspect, render, watch, optimize | Works; tested automatically |
| Live preview, automatic updates, profile, publish | Works; tried in Roblox Studio 0.751 |
| Glow, beams, trails, sound, camera shake, loops, auras | Automatic tests pass; Studio check in progress |
| Cinematics (0.10): `camera` and `world` layers, `stops`, `solid`, `gear`/`hand`/`numeral`, `render --video`; template `last_second` | Automatic tests pass, looks right in `snowflake render`; **not yet seen in Studio** |
| Torn portal (branch `torn-portal`): `window`, `tube`/`strip`/`polygon` meshes, mask `outside`, `preview.target`; template `torn_portal` | Automatic tests pass, looks right in `snowflake render`; **not yet seen in Studio** |
| Materials, curve presets, `animation.move`, `compose` | Work in Studio, except for the faults below |
| Auras from parts (0.8): `shell`, `bolt`, `lash` meshes, `copies`, `toward_camera`, particle `flipbook`, `recolor` | Automatic tests pass, looks right in `snowflake render`; **not yet seen in Studio** |
| Simulations (0.9): `simulation` layers, 42 of them, `simulations`, `simulate` | Automatic tests pass, looks right in `snowflake render`; **not yet seen in Studio** |
| Designed sounds (`sounds.py`): `design`/`recipe` layers, `mix`, `sound list/render/check/link`, sound in `render --video` | Automatic tests pass, also of the runtime under Lune. **Nobody has listened to it critically yet, and the soundtrack was never imported or played in Studio** |
| MCP server (`server.py`, `snowflake mcp`) | Tested with a real client over stdio. `preview_in_studio` and `upload_plan` were not tried with a real Studio; no agent of the owner uses it yet |
| Template library (`library.py`, `snowflake templates`) | Works; tested with folders and a local Git repository. No public collection of templates exists yet |
| `aura breakdown` | Read-only design plans from reusable styles and parts or the Abyssal Cosmic brief. Reports planning targets and checks for review after rendering. |
| `void_resonance` | Looping Abyssal Cosmic example with a procedural ground sigil, tendrils, mist, shards and a timed pulse. |
| `cinder_crown`, `astral_rift`, `aureate_ascension` | Offline GIF previews. The first two use video-inspired masks and preview.framing for wide and portrait renders. The Heavenly study uses `docs/heavenly_aura_prompt.md`. |

## Plan, in the order the owner approved

1. Check the untested parts above in Studio and fix what differs from `snowflake render`. On 2026-12-28 the owner gave the
   auras to another AI (Codex). Whoever works on something else should leave `templates/auras/` and
   `templates/aura_parts/` alone.
2. Simulations: done as own solvers in `sims/`, because the owner asked for as many good ones as possible. Next: see them
   in Studio, above all the loading time of the ones with one mesh per frame.
3. Known faults in Studio: `preview --shots` leaves some mesh layers out of the frozen pictures (normal playback shows
   them); the relief of materials (`NormalMap`) is hardly visible.
4. The MCP server and the template library exist. Plugins and Houdini only after the owner says so.

Snowflake Model (3D models) and Snowflake Animation (characters) are future products. **Do not build them yet.** Keep the
mesh, texture, cache and Roblox modules free of effect-specific code where that costs nothing, so they can share them.

## Decisions to respect

- The look of `ice_combo` is approved. Do not change its output. A dimmer version is on the branch `softer-glow`.
- `last_second` follows a prompt of the owner: gold and bronze only for the clock, white-hot only for the hands and the
  strike, blue only when time breaks, and one climax that hits five times harder than anything before it.
- The caster's own movement belongs to Snowflake Animation, which is not started. `preview.arm` only poses the figure that
  `render` draws.
- Glow is optional for each effect and layer, and off by default.
- Uploads to Roblox are permanent and belong to the owner's account. Ask before every upload; `publish --dry-run` lists
  them. Never save or publish the owner's game without being asked.
- The owner's reference pictures for auras: black hole with rings, clocks, screens, jellyfish, red lightning, white burst,
  crimson demon and a soft outline. Each has a style in `templates/auras/`.
- What the owner wants from auras: depth instead of flat pictures, flames that grow from a continuous base around the feet,
  a ground that always moves, and many layers and textures. But an aura contains only what the user asked for: no smoke or
  lightning by default when the prompt does not mention it.
- Seen in the owner's two reference videos: broken, pointed brush strokes racing around the floor; curved blades of light
  that live 0.1 to 0.2 s; slow smoke behind fast lashes; white only in thin cores; a dark body; some pieces in front of
  the body and some behind. Not made yet: glowing eyes, a body outline (Roblox `Highlight`), strands on the shoulders.

## How it fits together

```
effect.sfx.yaml -> project.py  finds files, joins in materials and other effects
                -> spec.py     schema and error messages (Pydantic)
                -> compiler.py textures, meshes and a list of plain layers ("ir")
                -> roblox.py   Luau modules, .rbxmx, preview place
                -> runtime/Runtime.luau  plays it in the game
render.py draws the same layers without Studio. It must match Runtime.luau; tests/test_runtime.py compares them.
```

- `textures.py`, `symbols.py`: generators that return (brightness, alpha). `material.py` combines them.
- `simulation.py`: the fluid solver behind smoke and fire. `sims/`: all simulations. `base.py` has `Take` (a recording),
  the registry and the checks of settings; `usage.py` says where a new effect puts each one. To add one, write a function
  with `@simulation(...)` whose arguments are its settings, and a line in `usage.py`; commands, checks and tests find it.
- `emitters.py`: turns sprite layers into ParticleEmitters for published effects.
- `assets.py`: remembers uploads in `snowflake.assets.json`. `studio.py`: talks to Roblox Studio's own MCP server.
- `sounds.py`: generators, designs, the mixer and the measurements. `compiler.py` collects designed sound layers in
  `Build.score`; `soundtrack(score)` mixes them into one stereo file as long as the effect takes to watch, silence of
  `stops` included. Loops wrap around. `Runtime.luau` plays that file next to the effect and corrects drift. Raise
  `sounds.CODE` when something sounds different, because `snowflake.assets.json` finds an imported file by its recipe.
- `library.py`: templates with picture, cost and tags in `templates/library.json` and `templates/pictures/`. After a change to a
  template, or to what it compiles to, run `python -m snowflake_vfx.library`; a test checks it.
- `server.py`: the MCP tools. Each one calls the command function of `cli.py` through `cli.answer`, which returns what `--json`
  prints. While a tool runs, `project.files_root` limits every file that an effect refers to; a new place that opens a file
  named by an effect must go through `project.inside`.
- `opencloud.py`: uploads a sound when `ROBLOX_API_KEY` is set. Tested only with a fake server.
- `optimize.py`: finds smaller textures that look the same. `cli.py`: the commands.
- `aura.py`: design plans and per-aura budget targets. The Abyssal Cosmic brief lives in `templates/aura_breakdowns/`.

A new layer field goes into `spec.py`, `compiler.py`, `render.py` and `Runtime.luau`, with a test that compares the last two.
If it is a length, add it to `LENGTHS` in `project.py`, or `compose` will not scale it.

## Development

```
pip install -e ".[dev]"
ruff check . && pytest -q -n auto
```

Install [Lune](https://github.com/lune-org/lune) 0.11 and put it on PATH or in `$LUNE`; without it, the tests of the Luau
code are skipped. CI runs on Linux and Windows for every push to `main`.

## What Roblox does (measured in Studio 0.751)

- `ParticleEmitter`, `Beam` and `Trail` accept only uploaded textures. An unpublished effect uses `BillboardGui`s, and
  plain ribbons.
- A `ParticleEmitter` draws two studs per unit of `Size`. Its `Brightness` matches a `BillboardGui`'s.
- `EditableImage` holds at most 1024x1024 pixels. A playtest has about 80 MiB for editable content, and each resizable
  `EditableMesh` reserves about 10, so the runtime makes them static one at a time.
- Every saved or published game must allow Mesh / Image APIs in Experience Settings > Security, unless the effect is published.
- `CreateSurfaceAppearanceAsync` refuses uploaded images. Published modules carry finished `SurfaceAppearance`s that the
  runtime copies.
- `AssetService:CreatePlatformContentAsync` uploads from Studio in Edit mode without an API key.
- Studio's scripts cannot upload audio (`CreatePlatformContentAsync`); a person imports it in the Asset Manager or the
  Creator Dashboard, or Open Cloud does it with a key. Files: .mp3, .ogg, .wav or .flac, under 20 MB and 7 minutes. Roblox's
  `audio/assets.md` and `cloud/guides/usage-assets.md` name different monthly quotas, so the code states none.
- The same texture can differ in its last bit between computers. Uploads are therefore also matched by their inputs.

## Known limits

- A player who has never loaded a published effect may see white shapes the first time. It was seen once, right after the upload.
- Studio refuses scripts over 200,000 characters. Effect data longer than `roblox.CHUNK` therefore travels as zstd-packed
  JSON in `Data_1`, `Data_2`, ... (`{ packed = n }` in `Data`); live updates always do. Shorter data stays readable.
- Tracks have 33 samples; layers over two seconds get up to 257 when 33 would blur them (`curves._rows`).
- `snowflake render` shows less glow than Studio, because Studio multiplies textures by `EmissiveStrength`.
- Gravity on a layer that is tilted by `transform.rotation` tilts with it.
