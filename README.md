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

`play` takes a CFrame whose -Z is forward, and returns a handle with `stop()` and `setSpeed(n)`. Effects run on the
client only; to show one to every player, fire a RemoteEvent and play it on each client.

**First, turn on *Allow Mesh / Image APIs*** in Experience Settings > Security of your game. The effect builds its
textures and meshes with `EditableImage` and `EditableMesh`, which Roblox blocks by default in every saved or published
game, also in Studio playtests, and limits by memory on each device. Snowflake keeps only textures and sweeping slashes editable; every other mesh is
turned into static content as soon as it is built.

## Commands

| Command | Purpose |
| --- | --- |
| `init`, `new`, `templates` | Set up a project; create an effect from a template |
| `bake` | Compile an effect into `build/<name>/` |
| `preview` | Play the effect in Studio: in a separate place, or with `--live` in the open one |
| `render` | Draw a contact sheet and GIF without Studio |
| `watch` | Rebuild when the effect file changes |
| `validate`, `inspect` | Check limits and budgets; show assets, costs and compiler choices |
| `export` | Write a single `.rbxmx` for your game |
| `texture generate` | One procedural texture |
| `mesh generate`, `mesh from-texture` | One mesh; or cut a mesh to a texture's silhouette |
| `simulate smoke`, `simulate fire` | Fluid simulation baked into a flipbook |
| `schema`, `codes`, `doctor` | Effect format, error codes, installed tools |

`--help` works on every command. `--quality mobile` builds a cheaper version of the same effect.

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
| `flipbook` | Simulated smoke or fire | `BillboardGui` stepping through a sprite sheet |
| `sprite` | Flares and glows | `BillboardGui` |
| `light` | A flash | `PointLight` |

- Positions are studs from the character's root: +X right, +Y up, -Z forward. The floor is at Y = -3.
- Keyframes are `[time, value, easing]`, with time from 0 to 1 over the layer's lifetime.
- `palette` colors every generated texture, so changing it re-themes the whole effect.
- `budget` turns costs into warnings; `bake --strict` turns warnings into failures.

Roblox has no additive blending for meshes and billboards, so glow comes from emissive strength and bloom.
`ParticleEmitter` supports additive blending, but only accepts uploaded images; it will be used once `publish` exists.

## For AI agents

- `--json` prints one JSON object with stats, compiler choices, warnings and errors.
- Errors have stable codes (`snowflake codes`) and the path of the field to fix, such as `layers.0.geometry.segments`.
- Exit codes: 0 success, 1 effect or build problem, 2 wrong usage.
- The same file and seed always give the same bytes, and unchanged assets come from a cache.
- `render` lets an agent look at its own work. `snowflake init` adds an `AGENTS.md` that explains the loop.

## Status

Phase 1 is done, plus the part of Phase 2 that gets an effect playing in Studio.

- **Next:** rebuild and replay in Studio on every save (`--watch` together with `--live`).
- **Later:** `publish`, `profile`, `material`, `animate`, cloth, liquids, destruction, Blender and Houdini backends,
  a Snowflake MCP server and an extension SDK. These commands do not exist yet.

## Development

```
uv venv && uv pip install -e ".[dev]"
ruff check . && pytest
```

`tests/test_runtime.py` runs the generated Luau under [Lune](https://github.com/lune-org/lune) and compares every part,
billboard and texture with the Python renderer. It is skipped when Lune is not on PATH.
