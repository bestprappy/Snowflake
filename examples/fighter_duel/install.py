"""Puts the duel into the place that is open in Roblox Studio: python install.py [part of the place's name]

Adds only ReplicatedStorage.Snowflake.fighter_duel, ReplicatedStorage.FighterDuel and StarterPlayerScripts.FighterDuelController.
`snowflake preview --live` is not used here, because it would replace the preview script of another effect in the place.
Uploads nothing, and does not save the place.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from snowflake_vfx import studio  # noqa: E402
from snowflake_vfx.cli import Quality, compile_named  # noqa: E402

BODY = """
local duel = game:GetService("ReplicatedStorage").FighterDuel
local d = Instance.new("HumanoidDescription")
-- The free Roblox "Man" body: rounder than the default blocks
d.Torso, d.LeftArm, d.RightArm, d.LeftLeg, d.RightLeg = 86500008, 86500036, 86500054, 86500064, 86500078
d.BodyTypeScale, d.ProportionScale = 1, 1
d.HeightScale, d.WidthScale, d.DepthScale, d.HeadScale = 0.92, 0.85, 0.9, 0.95
local rig = game:GetService("Players"):CreateHumanoidModelFromDescriptionAsync(d, Enum.HumanoidRigType.R15)
local body = Instance.new("Model")
body.Name = "Body"
for _, joint in rig:GetDescendants() do
	local from, to, c0, c1
	if joint:IsA("AnimationConstraint") then
		from, to = joint.Attachment0.Parent, joint.Attachment1.Parent
		c0, c1 = joint.Attachment0.CFrame, joint.Attachment1.CFrame
	elseif joint:IsA("Motor6D") then
		from, to, c0, c1 = joint.Part0, joint.Part1, joint.C0, joint.C1
	end
	if from then
		local note = Instance.new("Configuration")
		note.Name = joint.Name
		note:SetAttribute("From", from.Name)
		note:SetAttribute("To", to.Name)
		note:SetAttribute("C0", c0)
		note:SetAttribute("C1", c1)
		note.Parent = body
	end
end
for _, part in rig:GetChildren() do
	if part:IsA("BasePart") and part.Name ~= "HumanoidRootPart" then
		for _, child in part:GetChildren() do child:Destroy() end
		if part:IsA("MeshPart") then part.TextureID = "" end
		part.Anchored, part.CanCollide, part.CanTouch, part.CanQuery = true, false, false, false
		part.Material = Enum.Material.SmoothPlastic
		part.Parent = body
	end
end
rig:Destroy()
body.Parent = duel
local spear = Instance.new("Model")
spear.Name = "Spear"
local function piece(name, size, at, shape)
	local p = Instance.new("Part")
	p.Name, p.Size, p.CFrame = name, size, at
	p.Anchored, p.CanCollide, p.CanTouch, p.CanQuery = true, false, false, false
	p.Material, p.Color = Enum.Material.SmoothPlastic, Color3.fromRGB(196, 194, 192)
	if shape then p.Shape = shape end
	p.Parent = spear
	return p
end
piece("Shaft", Vector3.new(8.4, 0.17, 0.17), CFrame.new(0, 0, -0.8) * CFrame.Angles(0, math.rad(90), 0), Enum.PartType.Cylinder)
local tip = piece("Tip", Vector3.new(0.34, 0.14, 1.5), CFrame.new(0, 0, -5.2))
local m = Instance.new("SpecialMesh")
m.MeshType = Enum.MeshType.Sphere
m.Parent = tip
spear.WorldPivot = CFrame.identity
spear.Parent = duel
return `{#body:GetChildren()} pieces`
"""


def main() -> None:
    result = compile_named("fighter_duel", HERE, Quality.high)
    module = result.module
    with studio.StudioClient() as client:
        print(client.choose(sys.argv[1] if len(sys.argv) > 1 else None)["name"])
        if client.mode() != "Edit":
            sys.exit("Stop the playtest first")
        # Same steps as studio.install, without its preview script. Pieces that did not change are copied, not sent again.
        scripts = [c for c in module.children if c.cls == "ModuleScript"]
        keys = {c.name: studio._key(c.props[0][2]) for c in scripts}
        kept = json.loads(client.luau(f"""
local storage, http = game:GetService("ServerStorage"), game:GetService("HttpService")
local old = storage:FindFirstChild("SnowflakeIncoming")
if old then old:Destroy() end
local main = Instance.new("ModuleScript")
main.Name, main.Source, main.Parent = "SnowflakeIncoming", "", storage
local folder = game:GetService("ReplicatedStorage"):FindFirstChild("Snowflake")
local current = folder and folder:FindFirstChild("fighter_duel")
local kept = {{}}
for child, key in http:JSONDecode({studio.lua_string(json.dumps(keys))}) do
	local same = current and current:FindFirstChild(child)
	if same and same:GetAttribute("SnowflakeKey") == `{{key}}:{{#same.Source}}` then
		same:Clone().Parent = main
		table.insert(kept, child)
	end
end
return http:JSONEncode(kept)"""))
        studio.write_source(client, 'game:GetService("ServerStorage").SnowflakeIncoming', "fighter_duel", module.props[0][2])
        for child in scripts:
            if child.name not in kept:
                studio.stage(client, "SnowflakeIncoming", child.name, child.props[0][2])
        text = {n: studio.lua_string((HERE / n).read_text("utf-8")) for n in ("FighterDuel.luau", "Dashes.luau", "FighterDuelController.client.luau")}
        print(client.luau(f"""
local history, replicated = game:GetService("ChangeHistoryService"), game:GetService("ReplicatedStorage")
local scripts = game:GetService("StarterPlayer").StarterPlayerScripts
history:SetWaypoint("Before Fighter Duel")
local folder = replicated:FindFirstChild("Snowflake") or Instance.new("Folder")
folder.Name, folder.Parent = "Snowflake", replicated
local function replace(parent, name, new)
	local old = parent:FindFirstChild(name)
	if old then old.Parent = nil end
	new.Name, new.Parent = name, parent
	return old
end
replace(folder, "fighter_duel", game:GetService("ServerStorage").SnowflakeIncoming)
local duel = Instance.new("ModuleScript")
duel.Source = {text["FighterDuel.luau"]}
local dashes = Instance.new("ModuleScript")
dashes.Name, dashes.Source, dashes.Parent = "Dashes", {text["Dashes.luau"]}, duel
local old = replace(replicated, "FighterDuel", duel)
for _, name in {{ "Body", "Spear" }} do
	local kept = old and old:FindFirstChild(name)
	if kept then kept:Clone().Parent = duel end
end
local control = Instance.new("LocalScript")
control.Source = {text["FighterDuelController.client.luau"]}
replace(scripts, "FighterDuelController", control)
return "installed\""""))
        if client.luau('return tostring(game:GetService("ReplicatedStorage").FighterDuel:FindFirstChild("Body") ~= nil)').strip() != "true":
            print(client.luau(BODY))
        client.luau('game:GetService("ChangeHistoryService"):SetWaypoint("Fighter Duel")')
        print("scripts sent:", len(scripts) - len(kept), "of", len(scripts))


if __name__ == "__main__":
    main()
