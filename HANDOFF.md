# Handoff

For whoever continues this work, human or AI. Update this file at the end of every work session: replace what is out of
date instead of adding a log. Everything needed to continue is in this repository.

Last updated: 2026-12-29, version 0.10.2 (branch `world-cut`).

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
| Cinematics (0.10): `camera` and `world` layers, `stops`, `solid`, `gear`/`hand`/`numeral`, `render --video`; template `last_second` | Automatic tests pass, looks right in `snowflake render`. Seen in Studio with `examples/fighter_duel`: `camera`, `solid`, `gear`. Not checked there: `world`, `stops`, `hand`, `numeral` |
| Materials, curve presets, `animation.move`, `compose` | Work in Studio, except for the faults below |
| Auras from parts (0.8): `shell`, `bolt`, `lash` meshes, `copies`, `toward_camera`, particle `flipbook`, `recolor` | Automatic tests pass, looks right in `snowflake render`; **not yet seen in Studio** |
| Simulations (0.9): `simulation` layers, 42 of them, `simulations`, `simulate` | Automatic tests pass, looks right in `snowflake render`; **not yet seen in Studio** |
| Designed sounds (`sounds.py`): `design`/`recipe` layers, `mix`, `sound list/render/check/link`, sound in `render --video` | Automatic tests pass, also of the runtime under Lune. **Nobody has listened to it critically yet, and the soundtrack was never imported or played in Studio** |
| MCP server (`server.py`, `snowflake mcp`) | Tested with a real client over stdio. `preview_in_studio` and `upload_plan` were not tried with a real Studio; no agent of the owner uses it yet |
| Template library (`library.py`, `snowflake templates`) | Works; tested with folders and a local Git repository. No public collection of templates exists yet |
| `aura breakdown` | Read-only design plans from reusable styles and parts or the Abyssal Cosmic brief. Reports planning targets and checks for review after rendering. |
| `examples/fighter_duel` | A 12 s fight made after a reference video of the owner (key 3 in the place "Testing AI Capabilities"). See below. **Only on the branch `fighter-combo`; the last changes are not yet seen in Studio.** |
| `examples/world_cut` | A 19.6 s film made after a GIF of the owner: five rifts, one stroke that cuts the world open, claws. Seen in Studio from start to end, compared with the GIF at 118 moments. **Only on the branch `world-cut`**, which starts at `fighter-combo`. |
| `examples/effect_picker` | The menu of the place "Testing AI Capabilities": choose an effect, F plays it. |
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

## The fighter duel (`examples/fighter_duel`)

- `make_effect.py` holds every time, place and colour. It writes the five acts in `effects/` and `Dashes.luau`; never edit
  those by hand. Snowflake makes all effects, the floor, the camera, lights, shake and sounds. `FighterDuel.luau` moves the
  bodies, the glowing afterimages and the spear (Roblox parts), and sets and restores the light of the place.
- `python install.py Testing` puts it into the open place, without touching the preview script of `last_second`. It uploads
  and saves nothing. Studio was closed on 2026-12-28 after the last test, apparently without saving: install it again.
- Keys: 3 plays, R stops. To look at one moment, set the attribute `Freeze` of `FighterDuelController` to a time, and to
  nil to go on. The ice bow (key 2) places the camera in every frame, so the controller puts it away and brings it back.
- `python texture_sheet.py [stills]` draws the textures of each act with the layers that use them. The owner wants to see
  such pictures with every animation.
- Open: the wakes of the comets (`dash*_wake`) showed when frozen, but could not be seen in recordings of normal playback.
  They are now thinner, pointed and brighter; check them in a recording. Then check that keys 1 and 2 still work.

## The world cut (`examples/world_cut`) and the effect picker

- `make_effect.py` holds every time, place and colour and writes `effects/world_cut.sfx.yaml`; never edit that file by hand. Places
  are given as pixels of the reference picture plus a distance, and turned into studs by the camera of that moment.
- `effects/katana.sfx.yaml` is the sword and scabbard, a loop that hangs on an invisible model. `WorldCut.luau` poses the
  swordsman and three targets (copies of `StarterPlayer.StarterCharacter`), moves that model, hides the player's own character,
  turns the scene so that the sun stands at its left, and gives everything back at the end.
- `python install.py Testing` installs it, without uploading or saving. `require(ReplicatedStorage.WorldCut).play({ pause = 14.6 })`
  holds one moment. `python texture_sheet.py` draws all textures with their use; the owner wants to see them with every effect.
- **Offset world.** From the cut until it closes, the real floor is hidden locally and two halves with its material and squares take its
  place: a wedge on its side and two blocks each, clipped by the plane through the eye and the upper edge of the cut. The half above, its
  horizon and one target are displaced by the rows of `Tear.luau`, which `make_effect.py` also writes. Sky and clouds cannot slip:
  Roblox has no way to bend the picture on the screen. EditableMesh sheets were tried for the floor and lost its squares.
- **Depth.** The rifts and the cut are stacks of flat layers with `window` (see `Window` in `spec.py`): each frame the texture is put where
  the lines of sight from the camera meet a surface some studs behind the opening. `hold: shape` makes walls that follow the edge, `drift`
  and `turn` never end. Shapes `lens` and `quad` were made for it; textures `rim nebula shreds throat jaws smolder` too. It needs
  "Allow Mesh / Image APIs", or the windows look flat. Stones in front of the opening are ordinary `shard` particles.
- **One line.** The owner wants the cut as one straight line without a kink where it meets the ground, unlike the reference. The strips on
  the ground follow the plane through the eye and the line in the sky, for every moment (`sight`, `heading`), and end in front of the camera.
- See-through parts are drawn in the order of their centers, so a layer over the vortex needs the same center (`maelstrom_walls`).
- `play` has an option `stepped(time)`, called when the camera has its final place. RenderStepped connections have no reliable order.
- Bloom of the place is off during the film: at low graphics levels it turned thin white edges into rows of blinking dots.
- What is made ahead: textures, smoke, meshes and all paths. Computed live, because it depends on the camera: windows and the
  offset floor. Measured in Studio on the owner's laptop on 2026-12-29: windows 0.35 ms on average and 1.5 ms at most per frame, the floor
  0.1 and 0.4 ms, a whole step of the runtime 2.3 ms at most; about 60 frames per second for the whole film. Not measured on a phone.
- The effect has 148 of at most 160 layers. It uses more than half of the editable memory of a playtest, so two copies
  cannot be loaded at once; the picker frees one effect before it loads the next.
- Dark meshes in the sun turned gray: the sun's highlight on a plastic surface. A material with `metalness: 1, roughness: 0`,
  and `Lighting.EnvironmentSpecularScale = 0` during the film, keep them black.
- Different from the reference: the arm and claw are bluer and shaped differently, the slash has no hooks at its tips, and the clouds do
  not slip along the cut. The owner has not judged the version of 15:55 (Bangkok) on 2026-12-29 yet.
- The place on 2026-12-29: the old key scripts (`SnowflakePreview`, `FrostboundController`, `FighterDuelController`) are disabled, not
  deleted; the stage of the ice bow waits in `ReplicatedStorage.EffectStages`. The place was not saved by the AI.
- To add an effect to the menu, add a line to `EffectList.luau`. A Snowflake module that is not listed appears by itself.
- `test_wear_script_follows_the_attribute` fails in a folder with a `-` in its name, because it splits its output there.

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

`abyss.py`: the textures of torn space (`rift`, `abyss`, `maelstrom`, `rend`, `hide`). A generator in a new file must be named in
`cache.py`, or old pictures stay after a change.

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
- A part with any transparency is drawn with the see-through things, sorted by its middle. A large floor then hides the
  effects behind its middle, so `Runtime.luau` gives opaque `solid` meshes a transparency of exactly 0.
- A `PointLight` is about six times stronger than in `snowflake render`. Large flat sprites near the floor are cut by it in
  a straight line; bring them closer with `toward_camera` and make them smaller.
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
