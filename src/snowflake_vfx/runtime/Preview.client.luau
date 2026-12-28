--!nonstrict
-- Snowflake preview controls. Delete this script to remove them; the effect itself does not need it.
local Lighting = game:GetService("Lighting")
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local UserInputService = game:GetService("UserInputService")

local TRIGGER = Enum.KeyCode["__TRIGGER__"]
local CAMERA = "__CAMERA__"

local effect = require(ReplicatedStorage:WaitForChild("Snowflake"):WaitForChild("__EFFECT__"))
local player = Players.LocalPlayer
local slow = false
local handles = {}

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
label.Text = "Loading __EFFECT__..."
label.Parent = gui
gui.Parent = player:WaitForChild("PlayerGui")

local function showHelp()
	label.Text = `[{TRIGGER.Name}] Play __EFFECT__    [R] Reset    [G] Slow motion: {if slow then "on" else "off"}`
end

local ok, message = xpcall(effect.preload, function(problem)
	return `{problem}\n{debug.traceback()}`
end, effect)
if not ok then
	-- Show the reason itself, so that a screenshot is enough to report it.
	label.TextWrapped = true
	label.TextXAlignment = Enum.TextXAlignment.Left
	label.TextSize = 14
	label.Size = UDim2.new(0.8, 0, 0, 180)
	label.Text = `The effect could not load.\n{message}`
	gui:SetAttribute("Status", tostring(message))
	error(message, 0)
end
showHelp()

local function origin(): CFrame
	local character = player.Character or player.CharacterAdded:Wait()
	local root = character:WaitForChild("HumanoidRootPart") :: BasePart
	local _, yaw = root.CFrame:ToOrientation()
	return CFrame.new(root.Position) * CFrame.Angles(0, yaw, 0)
end

local function placeCamera(at: CFrame)
	local camera = workspace.CurrentCamera
	if CAMERA == "third_person" or not camera then
		return -- keep Roblox's normal follow camera
	end
	local offset = if CAMERA == "side"
		then Vector3.new(24, 6, -4)
		elseif CAMERA == "front" then Vector3.new(0, 6, -26)
		else Vector3.new(0, 30, -4)
	camera.CameraType = Enum.CameraType.Scriptable
	camera.CFrame = CFrame.lookAt((at * CFrame.new(offset)).Position, (at * CFrame.new(0, 1, -4)).Position)
end

local function play()
	local at = origin()
	placeCamera(at)
	table.insert(handles, effect:play(at, { speed = if slow then 0.2 else 1 }))
end

UserInputService.InputBegan:Connect(function(input, processed)
	if processed then
		return
	end
	if input.KeyCode == TRIGGER then
		play()
	elseif input.KeyCode == Enum.KeyCode.R then
		effect:stopAll()
		table.clear(handles)
	elseif input.KeyCode == Enum.KeyCode.G then
		slow = not slow
		for _, handle in handles do
			handle.setSpeed(if slow then 0.2 else 1)
		end
		showHelp()
	end
end)

-- `snowflake preview --live` sets Freeze to look at one moment of the effect, and clears it afterwards.
gui:GetAttributeChangedSignal("Freeze"):Connect(function()
	effect:stopAll()
	table.clear(handles)
	local at = gui:GetAttribute("Freeze")
	label.Visible = at == nil
	if at then
		local where = origin()
		local _, yaw = where:ToOrientation()
		gui:SetAttribute("Origin", `{where.X},{where.Y},{where.Z},{yaw}`)
		table.insert(handles, effect:play(where, { speed = 0, time = at }))
	end
end)

Lighting.ClockTime = 0
origin() -- wait for the character
task.wait(1)
play()
gui:SetAttribute("Status", "ready")
