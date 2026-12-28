# Working with Snowflake effects

Effects live in `effects/<name>.sfx.yaml`. Edit those files, never anything under `build/`.

1. `snowflake schema` prints the JSON schema of the effect format; `snowflake templates` lists starting points
   with their tags and costs.
2. `snowflake new <name> --template ice_combo` creates an effect.
3. `snowflake validate <name> --json` reports problems with stable codes and the path of the field to fix.
4. `snowflake render <name> --json` draws a contact sheet and a GIF. Look at them and adjust the effect.
5. `snowflake bake <name> --json` writes the Roblox package and its statistics to `build/<name>/`.
6. `snowflake preview <name>` opens a ready-made place in Roblox Studio. Press Play, then F.
7. `snowflake preview <name> --live --json` plays it in the place that is open in Studio and returns screenshots.
   Only use it on a place the person chose. `--live --remove` takes it out again.
8. `snowflake publish <name> --dry-run --json` lists what would be uploaded to Roblox. Uploads are permanent and belong
   to the owner of the open game, so only run it with `--yes` after the person agreed to that list.
9. `snowflake optimize <name> --json` writes `<name>_light`, which looks the same and costs less. `snowflake profile
   <name> --json` measures an effect in a Studio playtest.

10. `snowflake aura new <name> --with flames,embers --color "#30FF60"` makes a looping aura for a character from parts
    (`snowflake aura parts`), or start from `--style` and use `--with` and `--without`. Pick the parts that the person
    described; do not add smoke or lightning that nobody asked for.
    `snowflake aura export <name>` packages it with the script that players' `Aura` attribute controls.
    Before creating an aura, run `snowflake aura breakdown <name> --style <style> --json` or pass `--with` to review
    the proposed layers. `snowflake aura breakdown void_resonance --json` prints the Abyssal Cosmic design brief.
    For video references, compare a quiet frame and a peak frame with the render before settling on a style.
    Match the focal element's size relative to the avatar, camera elevation, direction of travel, flash duration
    and dark gaps. Use `cinder_crown` for a close crimson aura with a gaze and shoulder ribbons, or `astral_rift`
    for a striped overhead void with an equatorial disc. Reuse `rapids` for broken currents and `splinter` for
    tapered debris. Set preview.framing to aura or overhead_aura for the matching offline composition.
11. `snowflake compose <name> slash fire_burst@0.4:0,0,-8*1.5` joins effects. `snowflake material list` and
    `snowflake animate` show ready-made surfaces and curves.
12. `snowflake simulations` lists 42 simulations (water, cloth, breaking, explosions, growth, swarms) and `snowflake
    simulations <name>` its settings. `snowflake simulate <name> <effect> --set key=value` writes an effect file with it.
    In your own file, use a layer of `type: simulation`, or `type: flipbook` for a flat one that faces the camera.
13. For a cinematic, use layers of `type: camera` (one per shot) and `type: world` (drains the game's colors), and `stops`
    to hold everything still; the template `last_second` shows all of it. `snowflake render <name> --video` writes an MP4.
14. Give an effect sound with layers of `type: sound` and a `design` or `recipe` (`snowflake sound list`). `start` is the
    moment of the hit. Make one moment clearly the loudest, put `hush` or a `stops` before it, and keep the rest quiet.
    You cannot hear it, so run `snowflake sound check <name> --json`: look at `loudest_at`, `loudest_times_the_rest`, the
    offsets of the hits and `problems`. Then let the person listen to `snowflake sound render <name>` and say that you
    only measured it. Never ask for an API key in chat.
15. To move the character itself, use `snowflake animation` (R15). Start with `snowflake animation generate <name> --from
    sword_slash`, change the poses in `animations/<name>.motion.yaml` (`snowflake animation schema` explains them), then
    run `snowflake animation validate <name> --json`. Every finding names its frames, parts and size. Look at them with
    `snowflake animation render <name> --flagged`, fix the poses or run `animation repair`, and validate again: a
    correction can break another frame. `animation marker <name> --name Impact --time 0.4 --effect fire_burst` ties an
    effect to a moment. Passing every check does not mean it looks good, so look at `animation render <name>` too.

Add `--json` to get machine-readable output on stdout. Exit codes: 0 success, 1 effect or build problem, 2 wrong usage.
The same effect file and seed always produce the same effect.

Coordinates are in studs from the character's root: +X right, +Y up, -Z forward. The floor is at Y = -3.
Animation keyframes are `[time, value, easing]`, where time runs from 0 to 1 over the layer's lifetime.
