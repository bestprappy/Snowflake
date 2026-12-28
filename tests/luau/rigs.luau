-- Runs a rig library on stand-in models: anchored parts, or parts held by joints. Prints the places of the parts.
local fs = require("@lune/fs")
local luau = require("@lune/luau")
local process = require("@lune/process")
local roblox = require("@lune/roblox")
local serde = require("@lune/serde")

local package = roblox.deserializeModel(fs.readFile(process.args[1]))[1]
local job = serde.decode("json", fs.readFile(process.args[2]))
local environment = setmetatable({
	game = { GetService = function() return {} end },
	workspace = { BulkMoveTo = function(_, parts, frames)
		for i, part in parts do
			part.CFrame = frames[i]
		end
	end },
	typeof = function(v) return if type(v) == "userdata" then "CFrame" else type(v) end,
	CFrame = roblox.CFrame, Vector3 = roblox.Vector3, Enum = { BulkMoveMode = { FireCFrameChanged = 1 } },
}, { __index = getfenv and getfenv() or _G })
local function run(script)
	return luau.load(script.Source, { debugName = script.Name, environment = environment })()
end
local library = run(package.PartMotion).new({}, { name = "lib", sets = run(package.Sets), rigs = run(package.Rigs) })
local function class(...)
	local names = { ... }
	return function(_, name) return table.find(names, name) ~= nil end
end
local parts, all, joints = {}, {}, {}
for i, p in job.parts do
	parts[i] = { Name = p.name, Size = roblox.Vector3.new(table.unpack(p.size)), CFrame = roblox.CFrame.new(table.unpack(p.cframe)), IsA = class("BasePart") }
	table.insert(all, parts[i])
end
if job.joints then -- every part hangs on a core that does not move
	local core = { Name = "Core", Size = roblox.Vector3.one, CFrame = roblox.CFrame.new(0, 1, 0), IsA = class("BasePart") }
	for _, p in parts do
		local joint = { Part0 = core, Part1 = p, C0 = core.CFrame:ToObjectSpace(p.CFrame), C1 = roblox.CFrame.new(), Transform = roblox.CFrame.new(), IsA = class("Motor6D") }
		table.insert(joints, joint)
		table.insert(all, joint)
	end
end
local rig = library:rig(job.rig)
if job.joints then
	rig.data.count = nil
end
local moving = rig:bind({ GetScale = function() return 1 end, GetPivot = function() return roblox.CFrame.new() end, GetDescendants = function() return all end, IsDescendantOf = function() return true end })
local moments = {}
for _, action in job.actions do
	if action.play then
		moving:play(action.play, action.options)
	elseif action.blend then
		moving:blend(table.unpack(action.blend))
	else
		moving:step(action.step)
	end
	for _, joint in joints do
		joint.Part1.CFrame = joint.Part0.CFrame * joint.C0 * joint.Transform * joint.C1:Inverse()
	end
	local row = {}
	for i, p in parts do
		row[i] = { p.CFrame:GetComponents() }
	end
	table.insert(moments, row)
end
print(serde.encode("json", { moments = moments, drive = moving.drive, layers = #moving.layers }))
