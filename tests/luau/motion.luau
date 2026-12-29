-- Runs the real Motion module on stand-ins for a character and its AnimationTrack, and reports what it did.
local fs = require("@lune/fs")
local luau = require("@lune/luau")
local process = require("@lune/process")
local roblox = require("@lune/roblox")
local serde = require("@lune/serde")

local package = roblox.deserializeModel(fs.readFile(process.args[1]))[1]
local name = process.args[2]
local module = package:FindFirstChild(name)

local function signal()
	local handlers = {}
	return {
		Connect = function(_, handler)
			handlers[handler] = true
			return {
				Disconnect = function()
					handlers[handler] = nil
				end,
			}
		end,
		fire = function(...)
			for handler in table.clone(handlers) do
				handler(...)
			end
		end,
		count = function()
			local n = 0
			for _ in handlers do
				n += 1
			end
			return n
		end,
	}
end

local registered = nil
local services = {
	AnimationClipProvider = {
		RegisterAnimationClip = function(_, clip)
			registered = clip
			return "rbxassetid://local"
		end,
	},
	RunService = {
		IsStudio = function()
			return true
		end,
		IsClient = function()
			return true
		end,
	},
}
local environment = setmetatable({
	game = {
		GetService = function(_, service)
			return services[service]
		end,
	},
	Instance = roblox.Instance,
	Enum = roblox.Enum,
	CFrame = roblox.CFrame,
	Vector3 = roblox.Vector3,
	Color3 = roblox.Color3,
	ColorSequence = roblox.ColorSequence,
	NumberSequence = roblox.NumberSequence,
}, { __index = getfenv and getfenv() or _G })

local function run(script)
	return luau.load(script.Source, { debugName = script.Name, environment = environment })()
end

local data = run(module.Data)
local Motion = run(module.Motion)

local played = {}
local fakeParent = {
	WaitForChild = function(_, child)
		return { name = child }
	end,
}
environment.require = function(effect)
	return {
		preload = function() end,
		play = function(_, at, options)
			local record = { name = effect.name, at = { at:GetComponents() }, speed = options.speed }
			table.insert(played, record)
			return {
				stop = function()
					record.stopped = true
				end,
				setSpeed = function(value)
					record.speed = value
				end,
			}
		end,
	}
end
Motion = run(module.Motion)
local motion = Motion.new({ Parent = fakeParent, Name = name }, data)

local markers, ended = signal(), signal()
local track = { log = {} }
function track:GetMarkerReachedSignal(marker)
	assert(marker == "Snowflake")
	return markers
end
function track:Play(fade, weight, speed)
	self.log.play = { fade, weight, speed }
end
function track:AdjustSpeed(speed)
	self.log.speed = speed
end
function track:Stop(fade)
	self.log.stop = fade
end
function track:Destroy()
	self.log.destroyed = true
end
track.Ended = ended

local animator = {
	LoadAnimation = function(_, animation)
		track.log.id = animation.AnimationId
		return track
	end,
}
local humanoid = {
	RigType = roblox.Enum.HumanoidRigType.R15,
	IsA = function()
		return true
	end,
	FindFirstChildOfClass = function()
		return animator
	end,
}
local trail = { Enabled = false }
local root = { CFrame = roblox.CFrame.new(10, 3, -5) * roblox.CFrame.Angles(0, 0.7, 0), Position = roblox.Vector3.new(10, 3, -5) }
local character = {
	Name = "Character",
	FindFirstChildOfClass = function(_, class)
		return if class == "Humanoid" then humanoid else nil
	end,
	FindFirstChild = function(_, child)
		if child == "HumanoidRootPart" then
			return root
		elseif child == "SnowflakeWeapon" then
			return {
				FindFirstChild = function()
					return trail
				end,
			}
		end
		return nil
	end,
}
-- Enough of ToOrientation for a turn around the y axis, which Lune's CFrame also has.
local playing = motion:play(character, { speed = 0.5 })
local trails = {}
for _, marker in data.markers do
	if marker.name == "Snowflake" then
		markers.fire(marker.value)
		table.insert(trails, trail.Enabled)
	end
end
playing.setSpeed(0.2)
playing.stop(0.1, true)
ended.fire()

local frames = {}
for _, keyframe in registered:GetChildren() do
	local poses, marks = {}, {}
	for _, item in keyframe:GetDescendants() do
		if item.ClassName == "Pose" then
			poses[item.Name] = { item.CFrame:GetComponents() }
		else
			table.insert(marks, `{item.Name}={item.Value}`)
		end
	end
	table.sort(marks)
	table.insert(frames, { time = keyframe.Time, poses = poses, markers = marks })
end
table.sort(frames, function(a, b)
	return a.time < b.time
end)
print(serde.encode("json", {
	loop = registered.Loop,
	priority = registered.Priority.Name,
	frames = frames,
	played = played,
	trails = trails,
	log = track.log,
	listeners = markers.count(),
	trail = trail.Enabled,
}))
