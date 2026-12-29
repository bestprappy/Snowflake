--!nonstrict
-- A small menu of the effects in this place. Choosing one only loads it; F plays the chosen effect.
-- What is in the menu comes from ReplicatedStorage.EffectList.
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local TweenService = game:GetService("TweenService")
local UserInputService = game:GetService("UserInputService")

local player = Players.LocalPlayer
local snowflake = ReplicatedStorage:WaitForChild("Snowflake")
local List = require(ReplicatedStorage:WaitForChild("EffectList"))

local gui = Instance.new("ScreenGui")
gui.Name = "EffectPicker"
gui.ResetOnSpawn = false
gui.DisplayOrder = 10

local function origin(): CFrame
	local character = player.Character or player.CharacterAdded:Wait()
	local root = character:WaitForChild("HumanoidRootPart") :: BasePart
	local _, yaw = root.CFrame:ToOrientation()
	return CFrame.new(root.Position) * CFrame.Angles(0, yaw, 0)
end

-- Drivers -----------------------------------------------------------------------------------------
-- A driver returns { play, stop, unload }. `play` is called for every press of F.
local DRIVERS = {}

-- Any Snowflake effect. It is built when chosen and freed when another is chosen, because all of them together do
-- not fit into the memory that Roblox gives to editable pictures and meshes.
function DRIVERS.snowflake(entry)
	local module = snowflake:WaitForChild(entry.module)
	local effect = require(module:WaitForChild("Runtime")).new(module, require(module:WaitForChild("Data")))
	local loaded, problem = pcall(effect.preload, effect)
	if not loaded then
		pcall(effect.destroy, effect)
		error(problem, 0)
	end
	local film = false
	for _, layer in effect.data.layers do
		film = film or layer.kind == "camera"
	end
	local worn = nil
	local turn = 0
	local self = {}
	function self.stop()
		turn += 1
		worn = nil
		effect:stopAll()
		gui.Enabled = true
	end
	function self.play()
		local at = origin() * (entry.offset or CFrame.identity)
		if effect.data.loop then
			if worn then -- a looping effect goes on until F is pressed again
				worn.stop(0.4)
				worn = nil
			else
				worn = effect:play(at)
			end
			return
		end
		if film then -- it moves the camera, so one at a time and with nothing else in the picture
			self.stop()
			gui.Enabled = false
			local mine = turn
			task.delay(effect.duration, function()
				if mine == turn then
					gui.Enabled = true
				end
			end)
		end
		effect:play(at)
	end
	function self.unload()
		self.stop()
		effect:destroy()
	end
	return self
end

-- The ice bow is a scene with two figures. They stand in the world only while it plays.
local bow = nil
function DRIVERS.bow()
	local stage = ReplicatedStorage:WaitForChild("EffectStages"):WaitForChild("FrostboundStage")
	if not bow then
		stage.Parent = workspace
		local ok, made = pcall(function()
			return require(ReplicatedStorage:WaitForChild("Frostbound")).new()
		end)
		if ok then
			bow = made
			bow:select(0)
		end
		stage.Parent = ReplicatedStorage.EffectStages
		if not ok then
			error(made, 0)
		end
		player.PlayerGui:WaitForChild("FrostboundHUD").Enabled = false -- it names keys that no longer exist
	end
	local hud = player.PlayerGui:WaitForChild("FrostboundHUD")
	local ended = nil
	local self = {}
	function self.stop()
		if ended then
			ended:Disconnect()
			ended = nil
			bow:select(0)
			stage.Parent = ReplicatedStorage.EffectStages
			gui.Enabled = true
		end
	end
	function self.play()
		if ended then
			return -- the combo plays to its end
		end
		gui.Enabled = false
		stage.Parent = workspace
		bow:select(2)
		ended = hud:GetAttributeChangedSignal("CompletedCombos"):Connect(self.stop)
		for _ = 1, 5 do
			bow:click()
		end
	end
	self.unload = self.stop
	return self
end

-- The swordsman takes the player's place and everybody gets back to where they were at the end.
function DRIVERS.cut()
	local WorldCut = require(ReplicatedStorage:WaitForChild("WorldCut"))
	WorldCut.preload()
	return {
		play = function()
			gui.Enabled = false
			WorldCut.play({
				at = origin(),
				done = function()
					gui.Enabled = true
				end,
			})
		end,
		stop = WorldCut.stop,
		unload = WorldCut.unload,
	}
end

function DRIVERS.duel()
	local Duel = require(ReplicatedStorage:WaitForChild("FighterDuel"))
	Duel.preload()
	return {
		play = function()
			Duel.play({})
		end,
		stop = Duel.stop,
		unload = Duel.stop,
	}
end

-- The menu ----------------------------------------------------------------------------------------

local INK = Color3.fromRGB(22, 24, 30)
local LINE = Color3.fromRGB(70, 75, 88)
local TEXT = Color3.fromRGB(240, 242, 247)
local QUIET = Color3.fromRGB(165, 171, 184)
local CHOSEN = Color3.fromRGB(196, 40, 62)

local function make(class: string, properties, children: { Instance }?)
	local object = Instance.new(class)
	for name, value in properties do
		object[name] = value
	end
	for _, child in children or {} do
		child.Parent = object
	end
	return object
end

local function round(pixels: number)
	return make("UICorner", { CornerRadius = UDim.new(0, pixels) })
end

local function outline()
	return make("UIStroke", { Color = LINE, ApplyStrokeMode = Enum.ApplyStrokeMode.Border })
end

local WIDTH = 220
local opener = make("TextButton", {
	Name = "Open", AnchorPoint = Vector2.new(0, 1), Position = UDim2.new(0, 16, 1, -16), Size = UDim2.fromOffset(WIDTH, 44),
	BackgroundColor3 = INK, TextColor3 = TEXT, Font = Enum.Font.GothamMedium, TextSize = 15, AutoButtonColor = true,
	TextTruncate = Enum.TextTruncate.AtEnd, Text = "Effects", Parent = gui,
}, { round(8), outline() })
local panel = make("ScrollingFrame", {
	Name = "List", AnchorPoint = Vector2.new(0, 1), Position = UDim2.new(0, 16, 1, -68), Size = UDim2.new(0, WIDTH, 0, 0),
	BackgroundColor3 = INK, BorderSizePixel = 0, ScrollBarThickness = 4, CanvasSize = UDim2.new(),
	AutomaticCanvasSize = Enum.AutomaticSize.Y, ScrollingDirection = Enum.ScrollingDirection.Y, Visible = false, Parent = gui,
}, {
	round(8), outline(), make("UIListLayout", { Padding = UDim.new(0, 4), SortOrder = Enum.SortOrder.LayoutOrder }),
	make("UIPadding", {
		PaddingTop = UDim.new(0, 6), PaddingBottom = UDim.new(0, 6), PaddingLeft = UDim.new(0, 6), PaddingRight = UDim.new(0, 6),
	}),
	make("UISizeConstraint", { MaxSize = Vector2.new(WIDTH, 420) }),
})
local hint = make("TextLabel", {
	Name = "Hint", AnchorPoint = Vector2.new(0.5, 1), Position = UDim2.new(0.5, 0, 1, -16), Size = UDim2.fromOffset(0, 36),
	AutomaticSize = Enum.AutomaticSize.X, BackgroundColor3 = INK, BackgroundTransparency = 0.2, TextColor3 = TEXT,
	Font = Enum.Font.GothamMedium, TextSize = 15, Visible = false, Parent = gui,
}, { round(8), make("UIPadding", { PaddingLeft = UDim.new(0, 14), PaddingRight = UDim.new(0, 14) }) })

local entries = table.clone(List.entries)
local listed = table.clone(List.parts)
for _, entry in entries do
	if entry.module then
		listed[entry.module] = true
	end
end
for _, module in snowflake:GetChildren() do
	if not listed[module.Name] then
		table.insert(entries, { title = module.Name, module = module.Name })
	end
end

local buttons = {}
local wanted = nil -- the entry that was clicked last
local chosen = nil -- the entry that is loaded
local current = nil -- its driver
local loading = false

local function paint()
	for entry, button in buttons do
		local on = entry == wanted
		button.BackgroundColor3 = if on then CHOSEN else INK
		button.TextColor3 = if on then TEXT else QUIET
	end
	opener.Text = if wanted then wanted.title else "Effects"
end

local function say(text: string)
	hint.Text = text
	hint.Visible = true
	gui:SetAttribute("Status", text)
end

-- One at a time: whoever clicks quickly gets the last choice, not all of them.
local function load()
	if loading then
		return
	end
	loading = true
	while wanted ~= chosen do
		local entry = wanted
		if current then
			current.unload()
			current = nil
		end
		chosen = entry
		say(`Loading {entry.title}...`)
		task.wait() -- show the text before the work begins
		local ok, made = pcall(DRIVERS[entry.driver or "snowflake"], entry)
		if ok then
			current = made
			say(`Press F to play {entry.title}`)
		else
			warn(`EffectPicker: {entry.title} could not load: {made}`)
			say(`{entry.title} could not load. See the output.`)
		end
	end
	loading = false
end

for order, entry in entries do
	local button = make("TextButton", {
		Name = entry.title, LayoutOrder = order, Size = UDim2.new(1, 0, 0, 34), BackgroundColor3 = INK, BorderSizePixel = 0,
		TextColor3 = QUIET, Font = Enum.Font.GothamMedium, TextSize = 14, Text = entry.title, Parent = panel,
	}, { round(6) })
	button.Activated:Connect(function()
		wanted = entry
		paint()
		load()
	end)
	buttons[entry] = button
end

local open = false
opener.Activated:Connect(function()
	open = not open
	local height = math.min(#entries * 38 + 8, 420)
	if open then
		panel.Visible = true
	end
	local tween = TweenService:Create(panel, TweenInfo.new(0.16, Enum.EasingStyle.Quad), {
		Size = UDim2.fromOffset(WIDTH, if open then height else 0),
	})
	tween:Play()
	tween.Completed:Once(function(state)
		if state == Enum.PlaybackState.Completed and not open then
			panel.Visible = false
		end
	end)
end)

-- The only key that plays anything.
local context = make("InputContext", { Name = "EffectPickerInput" })
local press = make("InputAction", { Name = "PlayEffect", Type = Enum.InputActionType.Bool, Parent = context }, {
	make("InputBinding", { KeyCode = Enum.KeyCode.F }),
	make("InputBinding", { KeyCode = Enum.KeyCode.ButtonX }),
})
press.Pressed:Connect(function()
	if UserInputService:GetFocusedTextBox() then
		return
	elseif not current then
		if not loading then
			say("Choose an effect first")
		end
		return
	end
	current.play()
end)
context.Parent = ReplicatedStorage
gui.Parent = player:WaitForChild("PlayerGui")
