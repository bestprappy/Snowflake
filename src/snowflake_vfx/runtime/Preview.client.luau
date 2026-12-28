--!nonstrict
-- Snowflake preview controls. Delete this script to remove them; the effect itself does not need it.
local HttpService = game:GetService("HttpService")
local Lighting = game:GetService("Lighting")
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local Stats = game:GetService("Stats")
local UserInputService = game:GetService("UserInputService")

local TRIGGER = Enum.KeyCode["__TRIGGER__"]
local CAMERA = "__CAMERA__"
local STAGE = "__STAGE__"

local module = ReplicatedStorage:WaitForChild("Snowflake"):WaitForChild("__EFFECT__")
local effect = require(module)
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
-- The same as the key, for a touch screen or when the game window does not have the keyboard.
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

-- An effect that moves the camera is a film: it starts when asked, one at a time, with nothing in the picture.
local function isFilm(): boolean
	for _, layer in effect.data.layers do
		if layer.kind == "camera" then
			return true
		end
	end
	return false
end

local shown = 0
local function showControls(visible: boolean)
	shown += 1
	label.Visible = visible
	button.Visible = visible
end

local function showHelp()
	button.Visible = label.Visible
	label.Text = `[{TRIGGER.Name}] Play __EFFECT__    [R] Reset    [G] Slow motion: {if slow then "on" else "off"}`
end

local function describe(problem)
	return `{problem}\n{debug.traceback()}`
end

local loadStarted = os.clock()
local ok, message = xpcall(effect.preload, describe, effect)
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
gui:SetAttribute("LoadSeconds", os.clock() - loadStarted)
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
	if effect.data.loop then
		-- Worn on the character, so the key switches it on and off.
		local worn = table.remove(handles)
		if worn then
			worn.stop(0.4)
			return
		end
		table.insert(handles, effect:play(player.Character :: Model, { speed = if slow then 0.2 else 1 }))
	else
		local speed = if slow then 0.2 else 1
		local film = isFilm()
		if film then
			effect:stopAll()
			table.clear(handles)
			showControls(false)
		end
		table.insert(handles, effect:play(at, { speed = speed }))
		if film then
			local turn = shown
			task.delay(effect.duration / speed, function()
				if turn == shown then
					showControls(true)
				end
			end)
		end
	end
end
button.Activated:Connect(play)

UserInputService.InputBegan:Connect(function(input, processed)
	if processed then
		return
	end
	if input.KeyCode == TRIGGER then
		play()
	elseif input.KeyCode == Enum.KeyCode.R then
		effect:stopAll()
		table.clear(handles)
		showControls(true)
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
	showControls(at == nil)
	if at then
		local where = origin()
		local _, yaw = where:ToOrientation()
		gui:SetAttribute("Origin", `{where.X},{where.Y},{where.Z},{yaw}`)
		table.insert(handles, effect:play(where, {
			pause = if effect.data.loop then at + effect.duration else at,
			camera = false, -- the pictures are taken from a place of their own
		}))
	end
end)

-- `snowflake preview --live --watch` puts the changed effect in a folder and then raises Update.
gui:GetAttributeChangedSignal("Update"):Connect(function()
	local folder = ReplicatedStorage:FindFirstChild("SnowflakeUpdate")
	local fresh
	local loaded, problem = xpcall(function()
		-- The old version goes first, because both together may not fit the editable memory.
		effect:destroy()
		table.clear(handles)
		fresh = require(module:WaitForChild("Runtime")).new(folder, { packed = folder:GetAttribute("DataParts") })
		effect = fresh
		fresh:preload()
	end, describe)
	if loaded then
		showHelp()
		play()
	else
		label.Text = `The new version could not load: {problem}`
	end
	gui:SetAttribute("Status", if loaded then `updated {gui:GetAttribute("Update")}` else tostring(problem))
end)

-- `snowflake profile` sets Profile to a number of copies. The same stretch of time is measured without the
-- effect and with that many copies playing at once.
local function measure(seconds: number, each: (() -> ())?)
	local out = { frames = 0, cpu = {}, gpu = {}, frame = {}, draws = 0, triangles = 0 }
	local started = os.clock()
	while os.clock() - started < seconds do
		if each then
			each()
		end
		local dt = RunService.RenderStepped:Wait()
		out.frames += 1
		table.insert(out.frame, dt * 1000)
		table.insert(out.cpu, Stats.RenderCPUFrameTime * 1000)
		table.insert(out.gpu, Stats.RenderGPUFrameTime * 1000)
		out.draws = math.max(out.draws, Stats.SceneDrawcallCount)
		out.triangles = math.max(out.triangles, Stats.SceneTriangleCount)
	end
	for _, name in { "cpu", "gpu", "frame" } do
		local list = out[name]
		table.sort(list)
		out[name] = { median = list[#list // 2 + 1], p95 = list[math.ceil(#list * 0.95)] }
	end
	return out
end

gui:GetAttributeChangedSignal("Profile"):Connect(function()
	local copies = gui:GetAttribute("Profile")
	if not copies then
		return
	end
	effect:stopAll()
	table.clear(handles)
	showControls(false)
	local at = origin()
	-- Time spent in Snowflake's own code, summed per frame.
	local own, spent = { total = 0, worst = 0 }, 0
	local update = effect._update
	effect._update = function(...)
		local started = os.clock()
		update(...)
		spent += os.clock() - started
	end
	local played, problem = pcall(function()
		task.wait(0.5)
		local empty = measure(2)
		for i = 1, copies do -- build every copy first, so that building does not count as playing
			effect:play(at * CFrame.new((i - (copies + 1) / 2) * 3, 0, 0), { pause = 0 })
		end
		effect:stopAll()
		task.wait(0.5)
		for i = 1, copies do
			effect:play(at * CFrame.new((i - (copies + 1) / 2) * 3, 0, 0))
		end
		spent = 0
		local playing = measure(effect.duration, function()
			own.total += spent
			own.worst = math.max(own.worst, spent * 1000)
			spent = 0
		end)
		gui:SetAttribute(
			"ProfileResult",
			HttpService:JSONEncode({
				copies = copies,
				empty = empty,
				playing = playing,
				script = { mean = own.total * 1000 / playing.frames, worst = own.worst },
				load_seconds = gui:GetAttribute("LoadSeconds"),
			})
		)
	end)
	effect._update = nil -- back to the runtime's own
	effect:stopAll()
	showControls(true)
	if not played then
		gui:SetAttribute("ProfileResult", HttpService:JSONEncode({ problem = tostring(problem) }))
	end
end)

if STAGE == "grid" then
	Lighting.ClockTime = 0 -- light shows best in the dark
end
origin() -- wait for the character
if not isFilm() then
	task.wait(1)
	play()
end
gui:SetAttribute("Status", "ready")
