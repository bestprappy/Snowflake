local fs = require("@lune/fs")
local luau = require("@lune/luau")
local rb = require("@lune/roblox")
local function signal()
    local s = {}
    function s:Connect(fn)
        self.fn = fn
        return {Disconnect=function() self.fn=nil end}
    end
    return s
end
local function npc(x)
    local root = {Position=rb.Vector3.new(x,0,0), CFrame=rb.CFrame.new(x,0,0), Parent=true, Anchored=false, IsA=function() return true end}
    local hp = {Parent=true,Health=10, Died=signal(), AutoRotate=true}
    return {part=root, hp=hp, FindFirstChild=function() return root end, FindFirstChildOfClass=function() return hp end,
        IsA=function() return true end, IsDescendantOf=function() return true end}
end
local owner = {Character=npc(0),CharacterRemoving=signal()}
local another = npc(1)
local list = {npc(11),npc(6),npc(3),another,npc(100)}
local players = {PlayerRemoving=signal(),GetPlayerFromCharacter=function(_,v) return v==another end}
local config = {chain={count=3,reach=12,lift=7,rise=.8,slam=1.65,tag="Enemy"},seconds=2.5,cooldown=2}
local fired, hits = 0
local remote = {OnServerEvent=signal(),FireAllClients=function(_,_,start,targets)
    if start then fired+=1 hits=targets end
end}
local now, scheduled = 0, nil
local shared={WaitForChild=function(_,key) return if key=="Settings" then config else remote end}
local heartbeat = signal()
local services={Players=players,ReplicatedStorage={WaitForChild=function() return shared end},
    CollectionService={GetTagged=function() return list end},RunService={Heartbeat=heartbeat}}
local env = {game={GetService=function(_,key) return services[key] end},script={Name="Ability",Destroying=signal()},
    os={clock=function() return now end},Vector3=rb.Vector3,require=function(v) return v end,
    task={delay=function(_,fn) scheduled=fn end}}
luau.load(fs.readFile("src/snowflake_vfx/runtime/Ability.server.luau"),{environment=env})()
local cast=remote.OnServerEvent.fn
cast(owner,another)
assert(fired==1 and #hits==3 and hits[1]==list[3].part and hits[3]==list[1].part)
assert(not another.part.Anchored and not list[5].part.Anchored and owner.Character.part.Anchored)
now=1.3
heartbeat.fn()
assert(math.abs(hits[1].CFrame.Position.Y-7)<.001)
now=1.7
heartbeat.fn()
assert(not hits[1].Anchored and hits[1].CFrame.Position.Y==0)
scheduled()
cast(owner)
assert(fired==1 and not owner.Character.part.Anchored and owner.Character.hp.AutoRotate)
now=5
cast(owner)
assert(fired==2)
owner.Character.hp.Died.fn()
assert(not hits[2].Anchored and not owner.Character.part.Anchored)
luau.compile(fs.readFile("src/snowflake_vfx/runtime/Ability.client.luau"))
print("chain OK")
