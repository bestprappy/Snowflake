-- Runs the real PartMotion module on stand-in parts. Prints where everything is at the given moments.
local fs = require("@lune/fs")
local luau = require("@lune/luau")
local process = require("@lune/process")
local roblox = require("@lune/roblox")
local serde = require("@lune/serde")

local package = roblox.deserializeModel(fs.readFile(process.args[1]))[1]
local job = serde.decode("json", fs.readFile(process.args[2]))
local module = package:FindFirstChild(job.name)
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
local motion = run(module.PartMotion).new({}, run(module.Data))
local parts = {}
for i, p in job.parts do
	parts[i] = { Name = p.name, Size = roblox.Vector3.new(table.unpack(p.size)), CFrame = roblox.CFrame.new(table.unpack(p.cframe)), IsA = function(_, class) return class == "BasePart" end }
end
if job.rig then
	motion = motion:rig(job.rig)
end
local moving = motion:bind({ GetScale = function() return job.scale or 1 end, GetPivot = function() return roblox.CFrame.new() end, GetDescendants = function() return parts end, IsDescendantOf = function() return true end })
local marks, out = {}, {}
moving.onMarker = function(marker, clip)
	table.insert(marks, clip .. ":" .. marker.name)
end
for _, action in job.actions do
	if action.play then
		moving:play(action.play, action.options)
	elseif action.blend then
		moving:blend(table.unpack(action.blend))
	elseif action.stop then
		moving:stop()
	else
		moving:step(action.step)
	end
	local row = {}
	for i, p in parts do
		row[i] = { cframe = { p.CFrame:GetComponents() }, size = { p.Size.X, p.Size.Y, p.Size.Z } }
	end
	table.insert(out, { parts = row, base = moving.base and moving.base.name })
end
print(serde.encode("json", { marks = marks, moments = out }))
