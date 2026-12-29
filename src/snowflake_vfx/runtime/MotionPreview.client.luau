--!nonstrict
-- Snowflake Animation preview controls. Delete this script to remove them; the animation does not need it.
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local UserInputService = game:GetService("UserInputService")

local TRIGGER = Enum.KeyCode["__TRIGGER__"]
local motion = require(ReplicatedStorage:WaitForChild("Snowflake"):WaitForChild("__MOTION__"))
local player = Players.LocalPlayer
local slow = false
local playing = nil

local gui = Instance.new("ScreenGui")
gui.Name = "SnowflakePreview"
gui.ResetOnSpawn = false
local label = Instance.new("TextLabel")
label.AnchorPoint = Vector2.new(0.5, 1)
label.Position = UDim2.new(0.5, 0, 1, -24)
label.Size = UDim2.fromOffset(560, 40)
label.BackgroundColor3 = Color3.fromRGB(12, 18, 32)
label.BackgroundTransparency = 0.25
label.TextColor3 = Color3.fromRGB(213, 245, 255)
label.Font = Enum.Font.GothamMedium
label.TextSize = 16
label.Text = "Loading __MOTION__..."
label.Parent = gui
local button = Instance.new("TextButton")
button.AnchorPoint = Vector2.new(0.5, 1)
button.Position = UDim2.new(0.5, 0, 1, -72)
button.Size = UDim2.fromOffset(220, 48)
button.BackgroundColor3 = Color3.fromRGB(213, 245, 255)
button.TextColor3 = Color3.fromRGB(12, 18, 32)
button.Font = Enum.Font.GothamBold
button.TextSize = 20
button.Text = "Play"
button.Visible = false
button.Parent = gui
gui.Parent = player:WaitForChild("PlayerGui")

local function showHelp()
	label.Text = `[{TRIGGER.Name}] Play __MOTION__    [R] Stop    [G] Slow motion: {if slow then "on" else "off"}`
	button.Visible = true
end

local function stop(effectsToo: boolean)
	if playing then
		playing.stop(0.1, effectsToo)
		playing = nil
	end
end

local function play()
	local again = playing and playing.track.IsPlaying
	stop(false)
	if again and motion.data.loop then
		return -- the key switches a loop on and off
	end
	playing = motion:play(player.Character, { speed = if slow then 0.2 else 1 })
end

local function dress(character: Model)
	character:WaitForChild("HumanoidRootPart")
	motion:hold(character)
end

local ok, problem = xpcall(function()
	dress(player.Character or player.CharacterAdded:Wait())
	motion:preload()
end, function(message)
	return `{message}\n{debug.traceback()}`
end)
if not ok then
	label.TextWrapped = true
	label.TextXAlignment = Enum.TextXAlignment.Left
	label.TextSize = 14
	label.Size = UDim2.new(0.8, 0, 0, 180)
	label.Text = `The animation could not load.\n{problem}`
	gui:SetAttribute("Status", tostring(problem))
	error(problem, 0)
end
player.CharacterAdded:Connect(dress)
showHelp()

button.Activated:Connect(play)
UserInputService.InputBegan:Connect(function(input, processed)
	if processed then
		return
	end
	if input.KeyCode == TRIGGER then
		play()
	elseif input.KeyCode == Enum.KeyCode.R then
		stop(true)
	elseif input.KeyCode == Enum.KeyCode.G then
		slow = not slow
		if playing then
			playing.setSpeed(if slow then 0.2 else 1)
		end
		showHelp()
	end
end)

-- `snowflake animation preview --live` sets Freeze to look at one moment, and clears it afterwards.
gui:GetAttributeChangedSignal("Freeze"):Connect(function()
	stop(true)
	local at = gui:GetAttribute("Freeze")
	label.Visible = at == nil
	button.Visible = at == nil
	if at then
		local root = player.Character.HumanoidRootPart
		local _, yaw = root.CFrame:ToOrientation()
		gui:SetAttribute("Origin", `{root.Position.X},{root.Position.Y},{root.Position.Z},{yaw}`)
		playing = motion:play(player.Character, { fade = 0, effects = false })
		playing.track:AdjustSpeed(0)
		playing.track.TimePosition = math.min(at, motion.duration - 0.001)
	end
end)

task.wait(0.5)
play()
gui:SetAttribute("Status", "ready")
