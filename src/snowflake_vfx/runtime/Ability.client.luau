local player = game:GetService("Players").LocalPlayer
local shared = game:GetService("ReplicatedStorage"):WaitForChild(script.Name)
local settings = require(shared:WaitForChild("Settings"))
local remote = shared:WaitForChild("Cast")
local effect = require(shared:WaitForChild(string.sub(script.Name, 11)))
effect:preload()
local playing = {}
local gui = Instance.new("ScreenGui")
gui.Name, gui.ResetOnSpawn = script.Name, false
gui.Parent = player:WaitForChild("PlayerGui")
local slot = tonumber(shared:WaitForChild("Slot").Value)
local label = settings.key .. "    " .. string.upper(string.gsub(string.sub(script.Name, 11), "_", " "))
local button = Instance.new("TextButton")
button.AnchorPoint = Vector2.one
button.Position = UDim2.new(1, -20 - 160 * math.floor((slot - 1) / 5), 0.5, 46 * ((slot - 1) % 5) - 52)
button.Size = UDim2.fromOffset(152, 40)
button.Font = Enum.Font.GothamMedium
button.TextSize = 12
button.BackgroundColor3 = Color3.fromRGB(23, 30, 58)
button.TextColor3 = Color3.fromRGB(177, 245, 255)
button.Text = label
button.Parent = gui
Instance.new("UICorner", button).CornerRadius = UDim.new(0, 15)
local context = Instance.new("InputContext")
context.Parent = gui
local action = Instance.new("InputAction")
action.Type, action.Parent = Enum.InputActionType.Bool, context
local pads = {Enum.KeyCode.ButtonX, Enum.KeyCode.ButtonY, Enum.KeyCode.ButtonL1, Enum.KeyCode.ButtonR1, Enum.KeyCode.ButtonL2}
for _, code in {Enum.KeyCode[settings.key], pads[slot]} do
    local binding = Instance.new("InputBinding")
    binding.KeyCode, binding.Parent = code, action
end
local tap = Instance.new("InputBinding")
tap.UIButton, tap.Parent = button, action
context.Enabled = true
local nextUse = 0
action.Pressed:Connect(function()
    if os.clock() >= nextUse and not game:GetService("UserInputService"):GetFocusedTextBox() then
        remote:FireServer()
    end
end)
local function stop(character)
    local handle = playing[character]
    if handle then
        playing[character] = nil
        handle.stop()
    end
end
local listener = remote.OnClientEvent:Connect(function(character, start, targets)
    if not character then return end
    stop(character)
    if not start or not character.Parent then return end
    local own = character == player.Character
    if own then
        nextUse = os.clock() + settings.seconds + settings.cooldown
        task.spawn(function()
            while gui.Parent and os.clock() < nextUse do
                button.Text = string.format("%.1f s", nextUse - os.clock())
                task.wait(0.1)
            end
            if gui.Parent then button.Text = label end
        end)
    end
    local handle = effect:play(character, {camera = own, targets = targets})
    playing[character] = handle
    task.delay(settings.seconds, function()
        if playing[character] == handle then stop(character) end
    end)
end)
local removing = player.CharacterRemoving:Connect(stop)
script.Destroying:Connect(function()
    listener:Disconnect()
    removing:Disconnect()
    gui:Destroy()
    effect:destroy()
end)
