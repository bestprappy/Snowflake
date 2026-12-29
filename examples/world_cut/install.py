"""Puts the world cut into the place that is open in Roblox Studio: python install.py [part of the place's name]

Adds only ReplicatedStorage.Snowflake.world_cut, ReplicatedStorage.Snowflake.katana and ReplicatedStorage.WorldCut.
The scene copies its bodies from StarterPlayer.StarterCharacter. Uploads nothing, and does not save the place.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from snowflake_vfx import studio
from snowflake_vfx.cli import Quality, compile_named


def send(client, name: str) -> str:
    """Same steps as studio.install, without its preview script. Pieces that did not change are copied, not sent again."""
    module = compile_named(name, HERE, Quality.high).module
    scripts = [c for c in module.children if c.cls == "ModuleScript"]
    keys = {c.name: studio._key(c.props[0][2]) for c in scripts}
    kept = json.loads(
        client.luau(f"""
local storage, http = game:GetService("ServerStorage"), game:GetService("HttpService")
local old = storage:FindFirstChild("SnowflakeIncoming")
if old then old:Destroy() end
local main = Instance.new("ModuleScript")
main.Name, main.Source, main.Parent = "SnowflakeIncoming", "", storage
local folder = game:GetService("ReplicatedStorage"):FindFirstChild("Snowflake")
local current = folder and folder:FindFirstChild({studio.lua_string(name)})
local kept = {{}}
for child, key in http:JSONDecode({studio.lua_string(json.dumps(keys))}) do
	local same = current and current:FindFirstChild(child)
	if same and same:GetAttribute("SnowflakeKey") == `{{key}}:{{#same.Source}}` then
		same:Clone().Parent = main
		table.insert(kept, child)
	end
end
return http:JSONEncode(kept)""")
    )
    studio.write_source(
        client, 'game:GetService("ServerStorage").SnowflakeIncoming', name, module.props[0][2]
    )
    for child in scripts:
        if child.name not in kept:
            studio.stage(client, "SnowflakeIncoming", child.name, child.props[0][2])
    client.luau(f"""
local replicated = game:GetService("ReplicatedStorage")
local folder = replicated:FindFirstChild("Snowflake") or Instance.new("Folder")
folder.Name, folder.Parent = "Snowflake", replicated
local old = folder:FindFirstChild({studio.lua_string(name)})
if old then old.Parent = nil end
local new = game:GetService("ServerStorage").SnowflakeIncoming
new.Name, new.Parent = {studio.lua_string(name)}, folder
return "ok\"""")
    return f"{name}: sent {len(scripts) - len(kept)} of {len(scripts)} scripts"


def main() -> None:
    with studio.StudioClient() as client:
        print(client.choose(sys.argv[1] if len(sys.argv) > 1 else None)["name"])
        if client.mode() != "Edit":
            sys.exit("Stop the playtest first")
        client.luau('game:GetService("ChangeHistoryService"):SetWaypoint("Before World Cut")')
        for name in ("katana", "world_cut"):
            print(send(client, name))
        print(
            client.luau(f"""
local replicated = game:GetService("ReplicatedStorage")
local scene = replicated:FindFirstChild("WorldCut") or Instance.new("ModuleScript")
scene:ClearAllChildren()
local tear = Instance.new("ModuleScript")
tear.Name, tear.Source, tear.Parent = "Tear", {studio.lua_string((HERE / "Tear.luau").read_text("utf-8"))}, scene
scene.Name, scene.Source, scene.Parent = "WorldCut", {studio.lua_string((HERE / "WorldCut.luau").read_text("utf-8"))}, replicated
game:GetService("ChangeHistoryService"):SetWaypoint("World Cut")
local ok, problem = loadstring(scene.Source)
return if ok then "scene installed" else tostring(problem)""")
        )


if __name__ == "__main__":
    main()
