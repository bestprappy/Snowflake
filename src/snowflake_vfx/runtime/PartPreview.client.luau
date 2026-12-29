--!nonstrict
-- Snowflake Animation preview for models of parts: the number keys play the clips and sequences.
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local UserInputService = game:GetService("UserInputService")

local folder = ReplicatedStorage:WaitForChild("Snowflake")
local motion = require(folder:WaitForChild("__MOTION__"))
local model = folder:WaitForChild("__MOTION___model"):Clone()
model.WorldPivot = CFrame.identity
model:PivotTo(CFrame.new(0, 0, -14) * CFrame.Angles(0, math.pi, 0))
model.Parent = workspace
local moving = motion:bind(model)
local names, lines = {}, {}
for name in motion.data.clips do
	table.insert(names, name)
end
for name in motion.data.sequences do
	table.insert(names, name)
end
table.sort(names)
for i, name in names do
	table.insert(lines, `[{i}] {name}`)
end
local gui = Instance.new("ScreenGui")
gui.Name = "SnowflakePreview"
local label = Instance.new("TextLabel")
label.AnchorPoint = Vector2.new(0.5, 1)
label.Position = UDim2.new(0.5, 0, 1, -24)
label.Size = UDim2.new(0.8, 0, 0, 40)
label.BackgroundColor3 = Color3.fromRGB(12, 18, 32)
label.TextColor3 = Color3.fromRGB(213, 245, 255)
label.TextSize = 16
label.Text = table.concat(lines, "   ") .. "   (Shift: on top of what is playing)"
label.Parent = gui
gui.Parent = game:GetService("Players").LocalPlayer:WaitForChild("PlayerGui")
moving:play(names[1])
moving:start()
UserInputService.InputBegan:Connect(function(input, processed)
	local name = names[input.KeyCode.Value - Enum.KeyCode.One.Value + 1]
	if not processed and name then
		local add = UserInputService:IsKeyDown(Enum.KeyCode.LeftShift) and motion.data.clips[name] ~= nil
		moving:play(name, { add = add })
	end
end)
