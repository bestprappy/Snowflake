# Snowflake abilities

Open [the local gallery](index.html) for texture sheets and nine frames per example.
Generated movies and places live under the ignored `build/` directory. To generate them on a fresh
checkout, install Snowflake and FFmpeg and run the following from the repository root.

```sh
python examples/advanced/preview.py thunder_relay windings leviathan silk_rift forge
python examples/advanced/showcase.py
```

Open `examples/advanced/build/SnowflakeShowcase.rbxlx` in Studio and press Play. Use the buttons or
the keys below. Each cast locks the caster until the end of playback. Each button then has a two-second
cooldown in this demo. The client returns its camera to the prior state after cinematic shots.
Forge keeps the existing camera. The movies use the offline renderer and synthesized audio.
The local place uses the runtime's sound fallbacks for unpublished tracks. No uploads are needed.
The showcase builder refuses to overwrite the place if it already exists.

| Key | Gamepad | Example | Source | Textures |
|---|---|---|---|---|
| F | X | [Thunder Relay](gallery/thunder_relay.jpg) | [YAML](effects/thunder_relay.sfx.yaml) | [Sheet](gallery/thunder_relay_textures.jpg) |
| Q | Y | [Windings](gallery/windings.jpg) | [YAML](effects/windings.sfx.yaml) | [Sheet](gallery/windings_textures.jpg) |
| E | L1 | [Leviathan](gallery/leviathan.jpg) | [YAML](effects/leviathan.sfx.yaml) | [Sheet](gallery/leviathan_textures.jpg) |
| T | R1 | [Silk Rift](gallery/silk_rift.jpg) | [YAML](effects/silk_rift.sfx.yaml) | [Sheet](gallery/silk_rift_textures.jpg) |
| V | L2 | [Forge](gallery/forge.jpg) | [YAML](effects/forge.sfx.yaml) | [Sheet](gallery/forge_textures.jpg) |

## Add a cast to a game

Use a local Roblox XML place. These examples assume the input copy is at `examples/advanced/game.rbxlx`.
Choose new output names. The source place is always preserved.

```sh
snowflake install thunder_relay -C examples/advanced --place examples/advanced/game.rbxlx --out examples/advanced/armed.rbxlx --key F --cooldown 3
snowflake uninstall thunder_relay examples/advanced/armed.rbxlx examples/advanced/clean.rbxlx
```

Omit `--place` to generate a standalone demo. To stack abilities, use the previous output as the next
input with a distinct key. Snowflake checks keys against its own installed abilities. Check your game's
existing controls for conflicts. The first five slots get gamepad bindings. The uninstaller requires
a matching ownership marker on all three objects under ReplicatedStorage, ServerScriptService and
StarterPlayerScripts. It leaves unrelated content alone. Test in a copy with the required EditableMesh
and EditableImage permissions and enough client memory before shipping.

## Authoring notes

* **Thunder Relay** selects up to three nearby NPCs on the server. Tag each enemy Model
  `SnowflakeEnemy`, with a live Humanoid and an unanchored HumanoidRootPart. Players and seated
  characters are excluded. Each jump searches within 32 studs of the previous hit. The targets rise
  seven studs and return to their starting transforms. This example applies no damage. Configure
  `chain` and consecutive mesh `hop` numbers starting at 1. A `conduit` spans each link.
  With no targets, only demo builds show authored crystal stand-ins. Real installs skip the cast.
* **Windings** uses a common `path` of 3D points. Choose `helix`, `braid` or `spring`.
  Set `twist` in degrees, `width`, `radius` and at least five `segments` per turn.
  Separate coincident waypoints and avoid instant reversals.
* **Leviathan** joins and caps a sequence of elliptical sections. For `loft`, each entry in
  `sections` is [x, y, z, radiusX, radiusY]. A mesh layer's `pitch` track rotates around its local X axis.
  The jaw, neck and eyes use separate meshes and tracks. The head is procedural and original.
* **Silk Rift** animates each playback using a private EditableMesh. The upper edge stays pinned.
  Set `flow` for the moving texture, `bulge` for bending and `tear_at` to start opening the pre-cut seam
  at a fraction of the layer lifetime. Omit it for an intact panel. Segments are capped at 28.
  Arbitrary cuts are unsupported. If a private mesh cannot be allocated, the panel stays static.
* **Forge** bakes two 36-frame 2D fluid simulations for flame and smoke, a glow and sparks.
  Computation runs on the development machine. The Roblox client plays the baked images.

## Optional CUDA bake

```sh
python -m pip install -e ".[gpu]"
snowflake bake forge -C examples/advanced --device auto --no-cache
python examples/advanced/check_cuda.py
```

The default is CPU. With `auto`, CUDA import, device or kernel failures retry on CPU. Use `gpu` to
require CUDA for supported operations. Check the JSON decisions for each layer with `--json`.
The CUDA path covers smoke and fire fluid steps and direct glow, spark, noise, smoke, streak,
rift and ember_sky textures. Other generators, masks, palette mapping, export and rendering use CPU.
Kernel compilation can make small jobs slower. The optional comparison script requires a CUDA device.
