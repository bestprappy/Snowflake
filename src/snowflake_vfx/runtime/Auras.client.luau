--!nonstrict
-- Snowflake auras. Shows an aura on every character that asks for one, on every player's screen.
-- A server script chooses: player:SetAttribute("Aura", "flame"), and player:SetAttribute("Aura", nil) to stop.
-- For anything else, such as an NPC: set the same attribute on the model and give it the tag "Aura".
local CollectionService = game:GetService("CollectionService")
local Players = game:GetService("Players")
local Workspace = game:GetService("Workspace")

local RANGE = 200 -- studs from the camera; an aura further away stops, which keeps crowded games fast
local FADE = 0.4 -- seconds

local effects = {} -- loaded auras by name; false for one that does not exist or cannot load
local worn = {} -- the aura that each model shows now

local function effectNamed(name: string)
	if effects[name] == nil then
		effects[name] = false -- until it has loaded, so that a slow aura is loaded once
		local module = script.Parent:FindFirstChild(name)
		if module and module:IsA("ModuleScript") then
			task.spawn(function()
				local ok, result = pcall(function()
					local effect = require(module)
					effect:preload()
					return effect
				end)
				if ok then
					effects[name] = result
				else
					warn(`The aura "{name}" could not load: {result}`)
				end
			end)
		else
			warn(`There is no aura named "{name}" in {script.Parent:GetFullName()}`)
		end
	end
	return effects[name]
end

local function update()
	local wanted = {}
	for _, player in Players:GetPlayers() do
		if player.Character then
			wanted[player.Character] = player:GetAttribute("Aura") or player.Character:GetAttribute("Aura")
		end
	end
	for _, model in CollectionService:GetTagged("Aura") do
		wanted[model] = wanted[model] or model:GetAttribute("Aura")
	end

	local camera = Workspace.CurrentCamera
	for model in wanted do
		if
			not model:IsDescendantOf(Workspace)
			or (camera and (model:GetPivot().Position - camera.CFrame.Position).Magnitude > RANGE)
		then
			wanted[model] = nil
		end
	end
	for model, now in worn do
		if wanted[model] ~= now.name then
			now.handle.stop(FADE)
			worn[model] = nil
		end
	end
	for model, name in wanted do
		if not worn[model] and type(name) == "string" and name ~= "" then
			local effect = effectNamed(name)
			if effect then
				worn[model] = { name = name, handle = effect:play(model) }
			end
		end
	end
end

while true do
	update()
	task.wait(0.2)
end
