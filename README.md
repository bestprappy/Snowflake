# Snowflake

The command-line VFX compiler for Roblox. **Describe. Simulate. Bake. Play.**

You (or an AI agent) describe an effect in a short YAML file. Snowflake generates the textures, meshes, fluid
simulation and Luau, and packs them into one Roblox model. Nothing has to be uploaded to try an effect in Studio.

![ice_combo, drawn by Snowflake's offline renderer](docs/images/ice_combo.gif)

*Drawn by `snowflake render`. Timing and motion are the same in Roblox; lighting and glow are an approximation.*

## Install

Needs Python 3.10 or newer.

```
pip install git+https://github.com/bestprappy/snowflake
snowflake doctor
```

## Your first effect

```
snowflake init my_vfx
cd my_vfx
snowflake bake ice_combo
snowflake preview ice_combo
```

`preview` builds a separate place file and opens it in Roblox Studio, so it never touches your own game.
Press **Play**, then **F** to play the effect, **R** to reset and **G** for slow motion.

```
✓ Build successful
  Textures        10
  Meshes          8
  Triangles       637
  Peak particles  59
  Asset files     1.45 MiB
  Roblox package  2.03 MiB
  Texture memory  8.83 MiB (uncompressed)
  Overdraw risk   medium (estimate)
  Warnings        0
```

### Preview in the game that is open in Studio

```
snowflake preview ice_combo --live
```

Add `--watch` to keep going: every time you save the effect file, Snowflake rebuilds it, swaps it into the running
playtest and plays it. Only textures that changed are sent again.

This sends the effect to the open place, starts a playtest, plays the effect and saves screenshots to
`build/ice_combo/studio/`. Run it again after a change to see the new version (add `--restart` if a playtest is still
running). It needs **Assistant > ... > Manage MCP Servers > Enable Studio as MCP server** in Studio, and
**Experience Settings > Security > Allow Mesh / Image APIs** in that game.

It only adds `ReplicatedStorage.Snowflake.<effect>` and a `SnowflakePreview` script in StarterPlayerScripts.
`--live --remove` takes both out again. With several places open, choose one with `--studio <part of its name>`.

## Use it in your game

`snowflake export ice_combo` writes `ice_combo.rbxmx`. Drag it into Studio, for example into ReplicatedStorage, and
play it from a LocalScript:

```lua
local effect = require(game.ReplicatedStorage.ice_combo)
effect:preload() -- optional: avoids a pause the first time
effect:play(character:GetPivot())
```

`play` takes a CFrame whose -Z is forward, or a character, model or part that the effect then follows. It returns a handle
with `stop(fadeSeconds)` and `setSpeed(n)`. Effects run on the
client only; to show one to every player, fire a RemoteEvent and play it on each client.

An exported effect builds its textures and meshes with `EditableImage` and `EditableMesh`. Roblox blocks those by
default in every saved or published game, also in Studio playtests, and limits their memory on each device. So either
**turn on *Allow Mesh / Image APIs*** in Experience Settings > Security of your game, or publish the effect's assets:

### Publish the assets to Roblox

```
snowflake publish ice_combo --dry-run
snowflake publish ice_combo
```

This uploads the textures and meshes through the game that is open in Studio, so it needs no API key. That game must be
saved to Roblox, and its owner owns the uploads. **Uploads are permanent**: `publish` lists them and asks first (or pass
`--yes`), and you can only archive them on the [Creator Dashboard](https://create.roblox.com/dashboard/creations).

The result is `build/ice_combo/ice_combo.published.rbxmx`: about 50 KB instead of 2 MB, and no editable memory apart
from sweeping slashes. Sprites and flipbooks up to 40 studs become real `ParticleEmitter`s. `bake`, `export` and
`preview` build the same version with `--published`.

`snowflake.assets.json` records what was uploaded. Keep it in version control, so nothing is uploaded twice.

## Commands

| Command | Purpose |
| --- | --- |
| `init`, `new` | Set up a project; create an effect from a template |
| `templates`, `templates gallery`, `templates install` | Browse templates; get more from a folder or Git |
| `bake` | Compile an effect into `build/<name>/` |
| `preview` | Play the effect in Studio: in a separate place, or with `--live` in the open one |
| `render` | Draw a contact sheet and GIF without Studio |
| `watch` | Rebuild when the effect file changes |
| `profile` | Measure frame time, script time and draw calls in a Studio playtest |
| `optimize` | Write a cheaper copy of an effect that looks the same |
| `validate`, `inspect` | Check limits and budgets; show assets, costs and compiler choices |
| `publish` | Upload an effect's textures and meshes to Roblox (and its sound, with an Open Cloud key) |
| `export` | Write a single `.rbxmx` for your game |
| `aura styles`, `aura parts`, `aura breakdown`, `aura new`, `aura export` | Plan and build looping effects that a character wears |
| `compose` | Join several effects into one, each at its own time, place and size |
| `sound list`, `sound render`, `sound check`, `sound link` | Make sounds from numbers, hear and measure them, use them in the game |
| `material list`, `material new`, `material render` | Combine textures into materials that effects share |
| `animate` | Ready-made curves such as pulse, flicker, spring and bounce |
| `texture generate` | One procedural texture |
| `mesh generate`, `mesh from-texture` | One mesh; or cut a mesh to a texture's silhouette |
| `simulations`, `simulate` | 42 simulations: water, cloth, breaking things, explosions, growth and more |
| `animation ...` | Animate R15 characters and check every frame; see [Animations](#animations) |
| `mcp` | Serve these commands to AI agents as tools |
| `schema`, `codes`, `doctor` | Effect format, error codes, installed tools |

`--help` works on every command. `--quality mobile` builds a cheaper version of the same effect.

### Templates

```
snowflake templates --tag ice                                   # what there is, with its cost
snowflake templates gallery                                     # the same with pictures, as a web page
snowflake templates install https://github.com/someone/effects  # or a folder; add names when it holds several
snowflake new my_effect --template <name>
```

`install` copies a template to `templates/` and what it uses to `materials/`. It copies only effect files, materials and
PNGs, builds every template once before it writes anything, and does not replace your own files unless you pass `--force`.
Anyone can share templates: a repository with `.sfx.yaml` files in `templates/` or `effects/` is enough. Give each a
`description` and `tags`.

### Sounds

Snowflake makes sounds itself: 17 generators such as `whoosh`, `crack`, `sub`, `riser`, `glass` and `bell`, and 15 designs
that combine them, such as `heavy_impact`. No recording is used. `start` is always the moment of the hit; a build-up comes
before it by itself.

```yaml
mix: { loudness: -18, stops: silent }      # what is heard while a `stops` holds the picture
layers:
  - { name: strike, type: sound, design: heavy_impact, start: 1.2, hush: 0.3, room: 0.2, fallback: { sound: boom } }
  - name: ticks
    type: sound
    recipe:                                 # your own mix; `at` counts from the hit, `gain` is in decibels
      - { generator: tick, pitch: 1500, weight: 0.6 }
      - { generator: metal, pitch: 330, seconds: 0.4, gain: -9, at: 0.02 }
    start: 0.2
    repeats: 5                              # or times: [0, 0.3, 0.5]
    every: 0.2
    variation: 0.4
```

`hush` is complete silence before the hit, `duck` lowers the other sounds at it, `room` adds reverb. A part also takes
`brightness`, `drive`, `low_cut`, `high_cut`, `fade_in`, `fade_out`, `pan` and `reverse`.

```
snowflake sound render glass            # listen to one generator or design
snowflake sound render my_effect        # the whole soundtrack as WAV
snowflake sound check my_effect         # level, clipping, and each hit against the picture
snowflake render my_effect --video      # an MP4 with the sound
```

All designed sounds of an effect become **one** file, so the game needs one asset and plays exactly what you heard.
Studio's scripts cannot upload sounds. Import the WAV in Studio's Asset Manager, then run
`snowflake sound link my_effect <asset id>`. If the environment variable `ROBLOX_API_KEY` holds an Open Cloud key,
`publish` uploads it instead, after the same question as for pictures. Until then the game plays each layer's `fallback`,
or nothing. A changed soundtrack needs a new import, and `bake` says so.

### Make an effect cheaper

```
snowflake optimize ice_combo
snowflake profile ice_combo_light --copies 5
```

`optimize` halves textures, flipbooks and mesh segments, draws every layer again and keeps the smallest version that
looks the same (`--tolerance` sets how strict it is). `ice_combo` goes from 8.8 to 1.7 MiB of texture memory. The result
is a new effect file; the original stays. `profile` measures several copies at once in a playtest. The numbers are for
your computer, so test on a phone too.

### Auras

![Flame, lightning, frost, shadow and divine](docs/images/auras.png)
![Void, clockwork, hologram, ocean, rage, awakened, demon and spirit](docs/images/auras_more.png)

```
snowflake aura styles                                   # ready-made auras
snowflake aura parts                                    # what they are made of: flames, bolts, smoke, swirl...
snowflake aura breakdown void_resonance --json           # Abyssal Cosmic design brief
snowflake aura new crimson --style cinder_crown          # red shoulder ribbons and glowing eyes
snowflake aura new eclipse --style astral_rift           # overhead void with a horizontal disk
snowflake render eclipse --fps 20
snowflake aura breakdown toxic --style flame --without smoke --with bolts
snowflake aura new void_resonance --style void_resonance  # runnable Abyssal Cosmic example
snowflake render void_resonance
snowflake aura new toxic --style flame --color "#30FF60" --without smoke --with bolts
snowflake aura new torch --with flames,embers           # only these two parts
snowflake preview toxic
snowflake aura export toxic -o auras.rbxmx
```

`aura breakdown` prints a design plan as YAML or JSON. `void_resonance` selects the Abyssal Cosmic brief, which you can
also use with another name via `--style abyssal_cosmic`. It includes texture and mesh assignments, motion, particle
settings, budget estimates and preview checks. With a reusable `--style` or `--with` selection, the plan lists the
corresponding layers and parts. `--quality lightweight|standard|premium` chooses planning targets. Compare the plan
with `validate`, `render` and `profile` after authoring the effect. The breakdown command only reads project files.

`aura new` writes a normal effect file with `loop: true`. Each part is one line in it, so an aura has what you ask for and
nothing else; delete a line to take a part out. Parts surround the body in 3D, and the ground moves too. `--color` derives the other
shades; `--palette` sets each one. Put the exported `Auras` folder in ReplicatedStorage. A server script then decides who
wears what, and every player sees it:

```lua
player:SetAttribute("Aura", "toxic") -- stays on after a respawn; nil takes it off
```

An NPC needs the same attribute on its model and the tag `Aura`. Auras more than 200 studs from the camera pause.

### Simulations

![Twenty of the simulations](docs/images/simulations.gif)

```
snowflake simulations                                   # all 42, by kind
snowflake simulations shatter                           # its settings and their limits
snowflake simulate shatter ice_wall --set pieces=60 --set force=30 --palette "#65CFFF"
snowflake simulate explosion boom
snowflake preview ice_wall
```

`simulate` works the physics out on your computer and writes a normal effect file, so nothing is calculated in the game;
Blender is not needed. Change the settings in the file, or put a simulation next to other layers. There are four kinds:

- **Changing shapes**, one mesh per frame: splash, flood, fountain, goo, lava, jelly, sand, ocean, ripples, tidal wave,
  whirlpool, flag, cape, curtain, vines, lightning and crystal growth. These cost the most memory.
- **Moving pieces**: shatter, explode, ground break, collapse, chain, leaves.
- **Moving sprites**: tornado, swarm, galaxy, fireworks, absorb, vortex ring, magnet.
- **Flat pictures**: smoke, fire, explosion, energy, portal, frost, crack, pattern, burn, shockwave, caustics, ink. They face
  the camera in a `flipbook` layer, and lie on the ground (or stand, when you turn them) in a `simulation` layer.

`simulate smoke` and `simulate fire` write a sprite sheet unless you add `--output effect`.

### Cinematics

```
snowflake new finale --template last_second
snowflake render finale --video --fps 30
```

[`last_second`](src/snowflake_vfx/templates/last_second.sfx.yaml) is a 15 second ultimate made of these pieces:

- `type: camera` moves the camera along a path, only for the player who casts it. One layer per shot; two layers in a row
  are a cut. It works together with `camera_shake`.
- `type: world` takes the light and color out of the game's world. Effects shine by themselves, so they keep theirs.
- `stops: [{ at: 10.5, seconds: 0.7 }]` holds everything still, the camera too.
- The shapes `gear`, `hand` and `numeral` with the textures `brass` and `dial`, and `solid: true` for things that hide what
  is behind them.
- The shape `horn` is a claw that curls by `angle`; with `rough: 0` it is a smooth blade or handle. The textures `rift`, `abyss`,
  `maelstrom`, `rend` and `hide` are for torn space and dark creatures.
- `preview: { stage: baseplate }` draws an empty place in Studio around the effect.
- `preview: { stage: meadow, arm: [...] }` gives `render` a colorful place and a figure that raises its arm. In the game,
  your own world and animation take their place.

### Holes with a depth

```
snowflake new tear --template torn_portal
```

[`torn_portal`](src/snowflake_vfx/templates/torn_portal.sfx.yaml) tears the air open, breaks the floor and reaches for
somebody. It is made of these pieces:

- `shape: tube` draws thick lines along `strands`, and `shape: strip` draws them flat. All strands of a layer are one mesh.
  `rough` makes them uneven, a radius for each point lets them end in a tip.
- `shape: polygon` fills any `outline`. With `width` it is only a band along the inside of the edge.
- `window: { depth: 6 }` shows the texture of a flat mesh as if it lay that far behind it. Several layers with different
  depths make a room. `mask: outside` keeps only what lies outside the outline, such as the walls of a pit.
- The textures `fibers`, `starfield`, `cloudbank` and `shaft`.
- `preview: { target: [x, y, z] }` gives `render` a second figure, for effects that reach for somebody.

A window needs `Allow Mesh / Image APIs`; without it, its picture lies flat on the surface.

### Join effects

```
snowflake compose finisher slash fire_burst@0.4:0,0,-8*1.5
```

This writes `finisher.sfx.yaml`, which plays `fire_burst` after 0.4 seconds, 8 studs ahead and 1.5 times as large. It
refers to the other files instead of copying them, so a change to `slash` also changes `finisher`.

### Animations

```
snowflake animation generate sword_slash --rig R15
snowflake animation bake sword_slash
snowflake animation preview sword_slash --key F
```

The last command opens a place in Studio where F plays the animation on your character, with its sword and its effect.
Nothing is uploaded: Studio can play an animation that is not on Roblox yet.

`snowflake animation list` shows the movements to start from: `sword_slash`, `heavy_slash`, `punch`, `cast`, `dodge`, `idle`,
`walk`, `run` and `jump`. The file in `animations/<name>.motion.yaml` holds key poses. In a pose you say where the hands are,
where the blade points, where the feet stand and how the body turns; Snowflake finds the elbows, knees and hips.

| Command | Purpose |
| --- | --- |
| `animation validate` | Look at every frame, and between frames where the weapon is fast |
| `animation repair` | Move the poses a little until the checks find less; writes a new file and a before-and-after picture |
| `animation render` | A sheet, one `--frame`, only the `--flagged` moments, or a `--video` |
| `animation marker` | Add a marker, and start an effect at it with `--effect` |
| `animation mirror`, `animation stretch` | Swap left and right (without a weapon); change the length |
| `animation rig inspect --studio` | Measure your own R15 character, so that `--rig` can use its proportions |

The checks look for a weapon or limbs inside the body, hands off the grip, joints that bend too far, parts under the ground,
sliding feet, sudden jumps, loops that do not close, lost balance and an `Impact` marker that is not at the fastest moment.
Boxes stand in for the body, so clothes and accessories are not checked.

For your game, upload `<name>.rbxmx` (a `KeyframeSequence`) from Studio and write its id into the motion file as `asset:`.
Without it, an animation plays only in Studio. Put `<name>.package.rbxmx` into `ReplicatedStorage`:

```lua
local motion = require(game.ReplicatedStorage.Snowflake.sword_slash)
motion:hold(character) -- a simple sword, if you have none of your own
local playing = motion:play(character)
playing.track:GetMarkerReachedSignal("Impact"):Connect(dealDamage)
```

### Rigs for pets, guns, boxes, food and bosses

Any model made of parts can move, without an upload. Select it in Studio, then:

```
snowflake animation rig presets                              # blob, biped, quadruped, flying, boss, gun, box, wheel, r6
snowflake animation parts measure Pet_TacoFox
snowflake animation rig propose Pet_TacoFox --type quadruped # guesses the bones; read the file and correct it
snowflake animation rig check Pet_TacoFox
snowflake animation rig render Pet_TacoFox                   # one colour for each bone
snowflake animation parts pack foodrigs                      # many rigs and the movements they share, in one module
```

Each type has its own ready-made movements (`rig presets` lists them), such as `walk`, `attack`, `reload`, `open` or `defeat`.
A library `animations/<name>.library.yaml` names the rigs and how heavy each kind moves. In a LocalScript:

```lua
local PartMotion = require(game.ReplicatedStorage.foodrigs)
local moving = PartMotion:rig("Pet/TacoFox"):bind(model)
moving:play("walk")
moving:start()
```

It moves anchored parts, `Motor6D` joints and `Bone`s. Only the player's own screen changes: hitboxes and the server do not.
The proposal is a guess from names, places and symmetry; look at the picture before you trust it. Motion capture does not exist.

### Models

```
snowflake model create ring --from donut     # or without --from: one box to begin with
snowflake model approve ring design
snowflake model blockout ring                # plain boxes, to judge sizes
snowflake model approve ring blockout
snowflake model build ring                   # mesh, texture, checks, and a picture from every side
snowflake model approve ring topology
snowflake model export ring                  # .rbxmx that needs no upload, .glb, .obj, .png, simpler versions
```

`models/<name>.model.yaml` lists the components. Each has a shape (`box`, `sphere`, `capsule`, `cylinder`, `torus`, `lathe`,
`extrude`, `sweep`, `loft`), operations (`extrude`, `inset`, `bevel`, `taper`, `twist`, `bend`, `bulge`, `jitter`, `paint`), and
can be repeated with `array`, `mirror` or `scatter`. The same file always gives the same model. `--from` knows `donut`, `pizza`,
`blaster` and `tentacle`.

| Command | Purpose |
| --- | --- |
| `model validate` (or `inspect`) | Triangles, holes, crowded edges, inward faces, overlapping texture, thin parts, size, pivot, weights |
| `model preview` | Textured, solid, wireframe and checker pictures; `--lods` for the simpler versions |
| `model unwrap`, `model texture` | How the surface lies on the texture; the texture itself |
| `model optimize` | Simplify to the budget, or to `--triangles`, with a picture before and after |
| `model revise ring --set components.icing.color=blue` | Change a value; the old file goes to `models/history`. Comments in the file are lost |

`mode: guided` waits for the approvals and takes one back when that stage changes. `automatic` and `manual` never wait.

```lua
local model, why = require(game.ReplicatedStorage.ring).build() -- build(2) is the first simpler version
if model then model:PivotTo(place) model.Parent = workspace else useYourOwnParts(why) end
```

Meshes and texture are made once and shared by every copy. Without an upload this needs *Allow Mesh / Image APIs* in the game's
security settings; otherwise `build` returns nil and the reason.

With `bones:` in the file the mesh bends, on automatic weights: every point follows the nearest bones, at most four. That is good
for tentacles, tails and simple limbs. Where two parts that touch belong to different limbs, `validate` says so (SF963); paint
those weights by hand in another program.

**What it does not do:** design a model from words (`create` writes a starting file; you or an AI agent fill it in), the anime
and realistic styles, cutting shapes out of each other, a Blender backend, and exact collision (only box or hull). Components
that cross keep the triangles inside each other. The simplest version, a quarter of the triangles, is for far away only.

### Materials

```
snowflake material new lava --from molten
snowflake material render lava --palette "#FF5A1A,#FFB040,#FFF3C0,#3A0A00"
```

A material combines several textures: blend, bend, cut out, dissolve, or flatten into cartoon bands. `relief`,
`roughness` and `metalness` add the maps of a `SurfaceAppearance`. Use one with `texture: { material: lava }`. A layer
of a material can also be your own PNG: `{ image: my_symbol.png }`.

### Texture to mesh

```
snowflake texture generate flake --type snowflake --size 512 --seed 42
snowflake mesh from-texture build/textures/flake.png --method alpha-contour --max-triangles 100
```

This traces the visible silhouette, simplifies it to your triangle limit and writes matching UVs, so transparent
pixels stop costing fill rate. `bake` does the same for flat layers when it saves at least 20% of the area.

## The effect format

An effect is a list of layers on a timeline. See [`ice_combo.sfx.yaml`](src/snowflake_vfx/templates/ice_combo.sfx.yaml)
for a full example, and `snowflake schema` for every field.

| Layer type | What it makes | In Roblox |
| --- | --- | --- |
| `mesh` | Arcs, rings, cones, planes, crystals, spikes | `MeshPart` + `SurfaceAppearance` |
| `particles` | Crystals, shards or sprites with gravity and drag | Cloned `MeshPart`s or `BillboardGui`s |
| `simulation` | A recorded simulation: shapes, pieces or sprites that move | `MeshPart`s or `BillboardGui`s |
| `flipbook` | A flat simulation that faces the camera | `BillboardGui` stepping through a sprite sheet |
| `sprite` | Flares and glows | `BillboardGui` |
| `light` | A flash | `PointLight` |
| `beam` | A bolt or ray between two points | `Beam` |
| `trail` | A ribbon along a path or an orbit | `Trail` |
| `camera` | Shots of a cinematic | The camera |
| `world` | A world without light and color | `Lighting` and `Atmosphere` |
| `sound` | A designed sound (see above), one of Roblox's built-in sounds, or your own asset | `Sound` |
| `camera_shake` | Shakes the camera, less with distance; off for players who reduce motion | The camera |

- Positions are studs from the character's root: +X right, +Y up, -Z forward. The floor is at Y = -3.
- Keyframes are `[time, value, easing]`, with time from 0 to 1 over the layer's lifetime.
- `animation.move` happens inside the layer's `transform`: a layer that is turned also moves in the turned direction.
- `palette` colors every generated texture, so changing it re-themes the whole effect.
- `budget` turns costs into warnings; `bake --strict` turns warnings into failures.

- `glow: true` on a layer, or `glow: { strength: 1.5, size: 0.3 }`, adds a soft halo of light. On the effect itself it
  applies to every layer that can glow. It is off by default.
- `opacity: { preset: flicker, low: 0.5, high: 1 }` replaces keyframes with a ready-made curve; `snowflake animate`
  shows them all. `animation.move` flies a layer along a path, and particles with it leave a trace.
- `loop: true` repeats an effect without a seam until `stop`.
- `attach: right_hand` puts a layer on a body part when the effect plays on a character. `follow: false` leaves it where
  it began.

The pictures of `preview --shots` stop the effect, so trails are missing in them.
Until an effect is published, beams and trails are plain ribbons without their texture, because Roblox only draws
uploaded images on them.
Roblox has no additive blending for meshes and billboards, so glow comes from emissive strength and bloom.
In a published effect, sprite layers play as `ParticleEmitter`s. Those pick each spark's speed and direction themselves,
within the ranges in the effect file.

## For AI agents

### As an MCP server

Agents that speak the [Model Context Protocol](https://modelcontextprotocol.io) can use Snowflake without its command line.
It needs Python 3.11 or newer. Install it, then add it to the agent you use:

```
pip install "snowflake-vfx[mcp]"
claude mcp add snowflake -- snowflake mcp --project "/full/path/to/project"
codex mcp add snowflake -- snowflake mcp --project "/full/path/to/project"
```

Codex stops waiting for a tool after 60 seconds, which is too short for large effects. Set `tool_timeout_sec = 600` under
`[mcp_servers.snowflake]` in `~/.codex/config.toml`.

The agent gets tools to look things up (`guide`, `schema`, `list_items`), to write effects (`create_effect`, `create_aura`,
`create_simulation`, `edit_effect`), to see and measure them (`render` returns the picture, `check`, `check_sound`), and to
`bake` or `preview_in_studio`. It reads and writes only in the project folder and cannot upload: `upload_plan` lists what
`snowflake publish` would do.

### With the command line

- `--json` prints one JSON object with stats, compiler choices, warnings and errors.
- Errors have stable codes (`snowflake codes`) and the path of the field to fix, such as `layers.0.geometry.segments`.
- Exit codes: 0 success, 1 effect or build problem, 2 wrong usage.
- The same file and seed always give the same bytes on one computer, and unchanged assets come from a cache.
- `render` lets an agent look at its own work. `snowflake init` adds an `AGENTS.md` that explains the loop.

## Status

Phase 1 is done, plus the parts of Phase 2 that play an effect in Studio and publish its assets.

- **Next:** cloth, liquids, destruction, Blender and Houdini backends,
  and an extension SDK. These commands do not exist yet.

[HANDOFF.md](HANDOFF.md) has the state of the work, the design and what Roblox does differently from its documentation.

## Development

```
uv venv && uv pip install -e ".[dev]"
ruff check . && pytest
```

`tests/test_runtime.py` runs the generated Luau under [Lune](https://github.com/lune-org/lune) and compares every part,
billboard and texture with the Python renderer. It is skipped when Lune is not on PATH.
