-- Runs Auras.client.luau against a few characters and prints what each step started and stopped.
local fs = require("@lune/fs")
local luau = require("@lune/luau")
local process = require("@lune/process")
local roblox = require("@lune/roblox")
local serde = require("@lune/serde")

local Vector3 = roblox.Vector3
local log = {}

local function object(name: string, x: number?)
	local self = { name = name, here = true, attributes = {} }
	function self:GetAttribute(key)
		return self.attributes[key]
	end
	function self:IsDescendantOf()
		return self.here
	end
	function self:GetPivot()
		return { Position = Vector3.new(x, 0, 0) }
	end
	return self
end

local ana, bo, npc = object("ana"), object("bo"), object("npc", 20)
ana.Character, bo.Character = object("ana", 0), object("bo", 500)

local function module(name: string)
	local effect = {}
	function effect:preload()
		assert(name ~= "broken", "broken on purpose")
		table.insert(log, `load {name}`)
	end
	function effect:play(target)
		table.insert(log, `{target.name} wears {name}`)
		return {
			stop = function()
				table.insert(log, `{target.name} stops {name}`)
			end,
		}
	end
	return {
		effect = effect,
		IsA = function()
			return true
		end,
	}
end
local modules = { flame = module("flame"), frost = module("frost"), broken = module("broken") }
local folder = {}
function folder:FindFirstChild(name)
	return modules[name]
end
function folder:GetFullName()
	return "Auras"
end

local services = {
	Players = {
		GetPlayers = function()
			return { ana, bo }
		end,
	},
	CollectionService = {
		GetTagged = function()
			return { npc }
		end,
	},
	Workspace = { CurrentCamera = { CFrame = { Position = Vector3.zero } } },
}

local steps = {
	function() -- bo is too far away
		ana.attributes.Aura, bo.attributes.Aura, npc.attributes.Aura = "flame", "flame", "frost"
	end,
	function() end,
	function()
		ana.attributes.Aura = "frost"
	end,
	function()
		ana.Character = object("ana2", 0) -- respawned
	end,
	function()
		ana.attributes.Aura, npc.attributes.Aura = "broken", "missing"
	end,
	function() end,
}

local environment = setmetatable({
	game = {
		GetService = function(_, name)
			return services[name]
		end,
	},
	script = { Parent = folder },
	require = function(found)
		return found.effect
	end,
	warn = function(text)
		table.insert(log, `warn {text}`)
	end,
	task = {
		spawn = function(f)
			f()
		end,
		wait = function()
			local step = table.remove(steps, 1)
			if not step then
				print(serde.encode("json", log))
				process.exit(0)
			end
			table.insert(log, "-")
			step()
		end,
	},
}, { __index = getfenv() })
luau.load(luau.compile(fs.readFile(process.args[1])), { environment = environment, injectGlobals = false })()
