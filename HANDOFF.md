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
  then check the actor lighting and frame time on target hardware. See rounds 2 and 3 below.

## Rounds 2 and 3 · abilities, models and baking

Open examples/advanced/index.html for the gallery and README.md in the same folder for build instructions.
`python examples/advanced/preview.py thunder_relay windings leviathan silk_rift forge` writes five movies
and 21 texture previews on five sheets. The three before sheets show the first pass before the new impact
spikes, clearer braids and larger fangs. `python examples/advanced/showcase.py` builds the local five-key
demo in examples/advanced/build/SnowflakeShowcase.rbxlx. Movies and places are local generated outputs.
Studio Play tested this file with all five buttons present. Remote casts created and removed the effects.
Four cinematic shots returned to Custom. Forge left the camera alone. Client/server code in the saved XML
matched all five pairs of source scripts. No Roblox uploads or edits to the owner's live game. No ice_combo changes.

Checks for d0adf8e on main with .venv/Scripts on PATH and Lune available

- `python -m pytest tests/test_ability.py tests/test_advanced.py -q` passed 10 tests. `ruff check .` passed.
- Before the final multi-slot change, `python -m pytest -q -n 4 -rs` passed 378 tests. With the new test,
  `python -m pytest -q -n 3 -rs` passed 365 with 10 failures and 4 errors during memory pressure.
  After closing both local demo Studios, `python -m pytest -q --lf -rs` passed all 14. All 379 covered.
- Studio initially reported OutOfMemoryGraphics when other jobs were active. Retrying after the suite
  finished worked. Open one demo at a time on this laptop. Only local Studio solo Play checked so far.
- Verified 40 local gallery references, decoded all five MP4s with FFmpeg and checked all 26 entries in
  examples/advanced/build/Snowflake-Showcase.zip. The local archive contains the gallery, recipes,
  movies and demo place. Use the build commands above on another machine.

### 4. Installable cast — เสร็จ (local XML + Studio Play)

src/snowflake_vfx/{ability.py,cli.py,runtime/Ability.*.luau}, tests/test_ability.py.
`snowflake install eventide -C examples/round1` and `snowflake uninstall eventide examples/round1/build/eventide/eventide.ability.rbxlx examples/round1/build/eventide/clean.rbxlx` passed.
--place takes an existing .rbxlx and --out writes a new file. Two installer tests passed including duplicate
keys, distinct slots and selective removal. Studio Play F verified cooldown, camera, anchor and AutoRotate
restoration on a local demo. Death cleanup tested in Lune. Commit d0adf8e. Next test touch and gamepad on devices.

### 5. Multi-target chain — เสร็จ (Lune + Studio Play)

src/snowflake_vfx/{spec,mesh,compiler,ability,cli}.py and runtime/{Ability.*,Runtime}.luau. Example
examples/advanced/effects/thunder_relay.sfx.yaml. `snowflake bake thunder_relay -C examples/advanced`
passed with zero warnings. `snowflake install thunder_relay -C examples/advanced --out examples/advanced/build/thunder_relay/demo.rbxlx`.
`lune run tests/luau/cast.luau` passed selection, three jumps, lift, slam, cooldown and death cleanup using mock services.
Without --place a demo uses the authored positions if there are no NPCs. In a real copy only tagged SnowflakeEnemy
NPCs are moved. No damage added. In local ThunderRelayDemo.rbxlx F chained three temporary tagged test NPCs.
Their Y positions went 2.5 → 9.5 → 2.5. Commit d0adf8e. Next test two simultaneous casters.

### 6. Path effects — เสร็จ (offline + Studio Play)

src/snowflake_vfx/{forms,mesh,spec}.py adds helix, braid and spring. Set path, twist in degrees, radius,
width and segments. Smoothed corners after the first windings preview. `python -m pytest -q tests/test_advanced.py`
passed 4 tests and the original windings bake had no warnings. Render via
`python examples/advanced/preview.py thunder_relay windings`. Studio Play verified Windings (Q) cast and cleanup.
Commit d0adf8e. Next measure frame time on mobile.

### 7. Procedural creatures — เสร็จ (offline + Studio Play)

src/snowflake_vfx/{forms,mesh,spec,compiler,render}.py and runtime/Runtime.luau add capped loft sections
[x,y,z,radiusX,radiusY] and animated local pitch. examples/advanced/effects/leviathan.sfx.yaml has
independent eye, jaw and neck tracks. `python examples/advanced/preview.py leviathan`, 45 meshes, 4316 triangles,
8 textures, no warnings. `python -m pytest -q tests/test_advanced.py` passed 5 at this step.
Studio Play verified Leviathan (E) cast and cleanup. Commit d0adf8e. Next review the bite from player camera angles.

### 8. Live fabric — เสร็จ (offline + Studio Play)

src/snowflake_vfx/{spec,mesh,forms,compiler,render}.py and runtime/Runtime.luau. `python examples/advanced/preview.py silk_rift`
renders the same pinned, bending and tearing sheet as the runtime equations. A pre-split center seam opens bottom up.
Fixed-size EditableMesh copies update positions and UVs per playback. If a copy cannot be made the mesh stays static.
`python -m pytest -q tests/test_advanced.py` passed 6 tests. Studio Edit ran updateFabric on an unparented
EditableMesh and measured gap 0.002 → 3.961 → 0.002, UV movement and stable top. Destroyed the test object.
Studio Play also verified 552 vertices on Silk Rift (T), one vertex moving 3.82 studs and its UV sample
changing by 0.060. Commit d0adf8e. Next profile multiple concurrent sheets on mobile.

### 9. CUDA textures and fluids — เสร็จ (local bake)

src/snowflake_vfx/{accelerator,cli,compiler,noise,simulation,textures}.py, pyproject.toml, tests/test_advanced.py,
examples/advanced/{effects/forge.sfx.yaml,check_cuda.py}. Run `python -m pip install -e ".[gpu]"` and
`snowflake bake forge -C examples/advanced --device auto --no-cache`. Use gpu to require CUDA, cpu for
the default. Auto retries a failed device job on CPU. Tests cover missing devices and kernel failure.
`python examples/advanced/check_cuda.py` on the RTX 4050 found zero pixel difference for all seven supported
direct generators and all four Forge images, including the smoke and fire flipbooks. No speedup claim.
An uncached run took about 17 s with GPU startup versus 7 s CPU. Masks, palette mapping and unsupported
recipes stay on CPU. This is offline 2D simulation. Studio Play verified Forge playback and cleanup.
No upload. Commit d0adf8e. Next benchmark larger batches after kernel warmup.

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
| Cinematics (0.10): `camera` and `world` layers, `stops`, `solid`, `gear`/`hand`/`numeral`, `render --video`; template `last_second` | Automatic tests pass, looks right in `snowflake render`. Seen in Studio with `examples/fighter_duel`: `camera`, `solid`, `gear`. Not checked there: `world`, `stops`, `hand`, `numeral` |
| Torn portal (branch `torn-portal`): `window`, `tube`/`strip`/`polygon` meshes, mask `outside`, `preview.target`; template `torn_portal` | Automatic tests pass, looks right in `snowflake render`; **not yet seen in Studio** |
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
- `ParticleEmitter`, `Beam`, `Trail` and `Decal` have `TextureContent` and draw a picture made with `EditableImage`, once it is fixed
  content (seen in a Studio playtest, not in a published game). `Runtime.luau` still draws meshes instead; real emitters would be cheaper.
- Studio refuses scripts over 200,000 characters. Effect data longer than `roblox.CHUNK` therefore travels as zstd-packed
  JSON in `Data_1`, `Data_2`, ... (`{ packed = n }` in `Data`); live updates always do. Shorter data stays readable.
- Tracks have 33 samples; layers over two seconds get up to 257 when 33 would blur them (`curves._rows`).
- `snowflake render` shows less glow than Studio, because Studio multiplies textures by `EmissiveStrength`.
- Gravity on a layer that is tilted by `transform.rotation` tilts with it.
