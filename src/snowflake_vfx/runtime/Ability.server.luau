-- Clients request a cast, never its targets, duration or cooldown.
local Players = game:GetService("Players")
local shared = game:GetService("ReplicatedStorage"):WaitForChild(script.Name)
local settings = require(shared:WaitForChild("Settings"))
local remote = shared:WaitForChild("Cast")
local ready, active = {}, {}
local function stop(player)
    if active[player] then active[player]() end
end

-- Greedy links. Only tagged NPCs may be moved. The client supplies no instances.
local function acquire(caster, spec)
    local hits, saved = {}, {}
    local at = caster.Position
    local candidates = game:GetService("CollectionService"):GetTagged(spec.tag)
    for _ = 1, spec.count do
        local best, nearest = nil, spec.reach
        for _, model in candidates do
            if not model:IsA("Model") or not model:IsDescendantOf(workspace) then continue end
            local part = model:FindFirstChild("HumanoidRootPart")
            local hp = model:FindFirstChildOfClass("Humanoid")
            if part and part:IsA("BasePart") and not part.Anchored and hp and hp.Health > 0
                and not Players:GetPlayerFromCharacter(model) and not hp.Sit then
                local distance = (at - part.Position).Magnitude
                if distance < nearest then best, nearest = part, distance end
            end
        end
        if not best then break end
        saved[best] = best.CFrame
        best.Anchored = true
        table.insert(hits, best)
        at = best.Position
    end
    local start = os.clock()
    local heartbeat
    local function release()
        if not heartbeat then return end
        heartbeat:Disconnect()
        heartbeat = nil
        for part, home in saved do
            if part.Parent then part.CFrame, part.Anchored = home, false end
        end
    end
    heartbeat = game:GetService("RunService").Heartbeat:Connect(function()
        local t = (os.clock() - start - spec.rise) / (spec.slam - spec.rise)
        if t >= 1 then release() return end
        if t < 0 then return end
        local height = 1 - (1 - math.min(t / 0.46, 1))^3 - (math.max(t - 0.68, 0) / 0.32)^3
        for part, home in saved do
            if part.Parent then part.CFrame = home + Vector3.yAxis * (spec.lift * height) end
        end
    end)
    return hits, release
end

remote.OnServerEvent:Connect(function(player)
    local now = os.clock()
    if active[player] or now < (ready[player] or 0) then return end
    local character = player.Character
    local humanoid = character and character:FindFirstChildOfClass("Humanoid")
    local root = character and character:FindFirstChild("HumanoidRootPart")
    if not root or root.Anchored or not humanoid or humanoid.Health <= 0 or humanoid.Sit then return end
    local targets, release
    if settings.chain then
        targets, release = acquire(root, settings.chain)
        if #targets == 0 then
            release()
            if not settings.demo then
                ready[player] = now + 0.25
                return
            end
            targets = nil
        end
    end
    ready[player] = now + settings.seconds + settings.cooldown
    local rotate = humanoid.AutoRotate
    local connections = {}
    local function finish()
        if active[player] ~= finish then return end
        active[player] = nil
        if release then release() end
        for _, c in connections do c:Disconnect() end
        if root.Parent then root.Anchored = false end
        if humanoid.Parent then humanoid.AutoRotate = rotate end
        remote:FireAllClients(character, false)
    end
    active[player] = finish
    root.Anchored, humanoid.AutoRotate = true, false
    table.insert(connections, humanoid.Died:Connect(finish))
    table.insert(connections, player.CharacterRemoving:Connect(finish))
    task.delay(settings.seconds, finish)
    remote:FireAllClients(character, true, targets)
end)
Players.PlayerRemoving:Connect(function(player)
    stop(player)
    ready[player] = nil
end)
script.Destroying:Connect(function()
    for player in table.clone(active) do stop(player) end
end)
