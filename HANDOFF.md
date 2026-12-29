# Handoff

For whoever continues this work, human or AI. Update this file at the end of every work session: replace what is out of
date instead of adding a log. Everything needed to continue is in this repository.

Last updated: 2026-12-29, version 0.10.2 (branch `snowflake-pipelines`, not merged or pushed).

## What this is

Snowflake is a command-line VFX compiler for Roblox: an effect is a YAML file, and `snowflake bake` turns it into
textures, meshes and Luau. It is for developers and for AI agents. The owner wants commands that an agent can use without
guessing: `--json`, stable error codes, the same output for the same input. `README.md` shows how to use it.

## State

| Part | State |
| --- | --- |
| Bake, validate, inspect, render, watch, optimize | Works; tested automatically |
| Live preview, automatic updates, profile, publish | Works; tried in Roblox Studio 0.751 |
| Glow, beams, trails, sound, camera shake, loops, auras | Automatic tests pass; Studio check in progress |
| Cinematics (0.10): `camera` and `world` layers, `stops`, `solid`, `gear`/`hand`/`numeral`, `render --video`; template `last_second` | Automatic tests pass, looks right in `snowflake render`; **not yet seen in Studio** |
| Materials, curve presets, `animation.move`, `compose` | Work in Studio, except for the faults below |
| Auras from parts (0.8): `shell`, `bolt`, `lash` meshes, `copies`, `toward_camera`, particle `flipbook`, `recolor` | Automatic tests pass, looks right in `snowflake render`; **not yet seen in Studio** |
| Simulations (0.9): `simulation` layers, 42 of them, `simulations`, `simulate` | Automatic tests pass, looks right in `snowflake render`; **not yet seen in Studio** |
| Designed sounds (`sounds.py`): `design`/`recipe` layers, `mix`, `sound list/render/check/link`, sound in `render --video` | Automatic tests pass, also of the runtime under Lune. **Nobody has listened to it critically yet, and the soundtrack was never imported or played in Studio** |
| MCP server (`server.py`, `snowflake mcp`) | Tested with a real client over stdio. `preview_in_studio` and `upload_plan` were not tried with a real Studio; no agent of the owner uses it yet |
| Template library (`library.py`, `snowflake templates`) | Works; tested with folders and a local Git repository. No public collection of templates exists yet |
| Snowflake Animation (`motion/`, `snowflake animation`) | Works in Studio. The sizes of the built-in block R15 are from memory, compare them with `animation rig inspect --studio` |
| Rigs for anything (`motion/bones.py`, `moves.py`, `parts.py`, `PartMotion.luau`) | Works in Studio: 103 rigs of Food Blasters bind and play every movement. **The r6 type was not tried on a real R6 character**; no motion capture |
| Snowflake Model (`model/`, `snowflake model`) | Works in Studio: donut, pizza, blaster, and a tentacle that bends on automatic weights. **Not made:** anime and realistic styles, boolean, Blender backend. No real phone was tried |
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

Snowflake Animation and Snowflake Model have first versions (see below). On 2026-12-28 the owner asked for both.

## Snowflake Model (`src/snowflake_vfx/model/`)

```
name.model.yaml -> spec.py -> builder.py  assemble (solid.py: shapes and operations) -> unwrap -> paint
                -> checks.py  SF972 to SF982      -> simplify.py  simpler versions; texture coordinates stay
                -> skin.py    bones and weights   -> preview.py   pictures without Studio
                -> export.py  .obj .glb .png and a module -> runtime/Model.luau
commands.py: the commands, and the approvals of guided mode (`models/<name>.approvals.json` holds a hash for each stage).
```

- `texture: palette` gives every colour one square, so it stays tiny; `baked` gives every piece its own place.
- `EditableMesh:AddBone` needs `Virtual = false`. Leaving it out is an error; `true` makes a bone for faces only.
- Editable memory in Studio is about 80 MB, and a resizable mesh takes 10 of it. So `Model.luau` and `Runtime.luau` turn each
  picture and mesh into fixed content (`CreateDataModelContentAsync`) at once and free the editable one.
- `tests/luau/model.luau` runs the generated module and is strict about both.

## Snowflake Animation (`src/snowflake_vfx/motion/`)

```
name.motion.yaml -> spec.py -> evaluate.py  poses to curves; arms, legs and hips by inverse kinematics
                 -> validate.py  every frame (SF911 to SF922)   -> repair.py  small changes until less is wrong
                 -> export.py    KeyframeSequence, module, preview place -> runtime/Motion.luau, MotionPreview.client.luau
draw.py draws it with the effects; generate.py and library/ hold the ready-made movements; commands.py the commands.
```

- The owner wants: native R15 first, no outside AI model; validation of every frame as a core feature, and a complete
  second check after each correction; joints as `Motor6D` and `AnimationConstraint`; no fixed proportions.
- A joint is `child = parent * C0 * Transform * C1^-1`; a `Pose` holds `Transform`. The test
  `test_keyframes_rebuild_the_movement` puts the skeleton together from the file alone and compares it.
- The hidden marker `Snowflake` starts effects (`effect 1`) and the trail; other markers are for the game.
- `repair` stops after a number of versions (`--tries`), never after a time: the same file must give the same result on a slow
  computer. It says so when it stopped before everything was tried.
- After a change to `evaluate.py` or `validate.py`, all nine movements must still have no flagged frame (tested).
- Known: walking at 12 studs/s and running at 24 or more give warnings. Hands have no fingers. Effects stay where the character
  stood when they started. A dropped keyframe may differ by 3 degrees between two samples.
- Not made: Blender, motion capture and text to motion, R6 and other skeletons, blending two animations into one file,
  animation graphs, and `animation publish` (each upload needs the owner's yes).
- Next: press F in the place "Testing AI Capabilities", compare the picture with `animation render`, measure a real avatar.

## Decisions to respect

- The look of `ice_combo` is approved. Do not change its output. A dimmer version is on the branch `softer-glow`.
- `last_second` follows a prompt of the owner: gold and bronze only for the clock, white-hot only for the hands and the
  strike, blue only when time breaks, and one climax that hits five times harder than anything before it.
- The caster's own movement belongs to Snowflake Animation. `preview.arm` only poses the figure that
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
- `ParticleEmitter`, `Beam`, `Trail` and `Decal` have `TextureContent` and draw a picture made with `EditableImage`, once it is fixed
  content (seen in a Studio playtest, not in a published game). `Runtime.luau` still draws meshes instead; real emitters would be cheaper.
- Studio refuses scripts over 200,000 characters. Effect data longer than `roblox.CHUNK` therefore travels as zstd-packed
  JSON in `Data_1`, `Data_2`, ... (`{ packed = n }` in `Data`); live updates always do. Shorter data stays readable.
- Tracks have 33 samples; layers over two seconds get up to 257 when 33 would blur them (`curves._rows`).
- `snowflake render` shows less glow than Studio, because Studio multiplies textures by `EmissiveStrength`.
- Gravity on a layer that is tilted by `transform.rotation` tilts with it.
