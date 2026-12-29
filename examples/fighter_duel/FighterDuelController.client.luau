--!nonstrict
-- Press 3 to play the duel, R to stop it. The module FighterDuel does the work.
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local UserInputService = game:GetService("UserInputService")

local Duel = require(ReplicatedStorage:WaitForChild("FighterDuel"))

-- The ice bow demo (key 2) places the camera in every frame, so it is put away first and brought back afterwards.
local function play(options)
	local bow = Players.LocalPlayer.PlayerScripts:FindFirstChild("FrostboundTest")
	local held = false
	for _, gui in Players.LocalPlayer.PlayerGui:GetChildren() do
		held = held or (bow ~= nil and gui:GetAttribute("Mode") == 2 and gui:GetAttribute("Shots") ~= nil)
	end
	if held then
		bow:Fire("one")
		task.wait() -- the signal arrives a moment later
	end
	options.done = function()
		if held then
			bow:Fire("two")
		end
	end
	Duel.play(options)
end

local context = Instance.new("InputContext")
context.Name = "FighterDuelInput"
context.Priority = 2050
context.Sink = false -- the other effects in this place keep their keys
context.Parent = Players.LocalPlayer:WaitForChild("PlayerScripts")

local function bind(name: string, key: Enum.KeyCode, run: () -> ())
	local action = Instance.new("InputAction")
	action.Name = name
	action.Type = Enum.InputActionType.Bool
	local binding = Instance.new("InputBinding")
	binding.KeyCode = key
	binding.Parent = action
	action.Parent = context
	action.Pressed:Connect(function()
		if not UserInputService:GetFocusedTextBox() then
			run()
		end
	end)
end

bind("PlayDuel", Enum.KeyCode.Three, function()
	-- One film at a time: The Last Second also holds the camera.
	if not Duel.playing and not workspace:FindFirstChild("Snowflake_last_second") then
		play({})
	end
end)
bind("StopDuel", Enum.KeyCode.R, Duel.stop)

-- Lets an agent or a test look at one moment: script:SetAttribute("Freeze", 4.3), and nil to go on.
script:GetAttributeChangedSignal("Freeze"):Connect(function()
	local at = script:GetAttribute("Freeze")
	if at then
		play({ pause = at })
	else
		Duel.stop()
	end
end)

local ok, problem = pcall(Duel.preload)
script:SetAttribute("Status", if ok then "ready" else tostring(problem))
if not ok then
	warn("FighterDuel could not load: " .. tostring(problem))
end
