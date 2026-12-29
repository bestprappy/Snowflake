--!nonstrict
-- The scene around the effect `world_cut`: a white swordsman who draws, cuts and sheathes, and three targets.
--
--   local WorldCut = require(ReplicatedStorage.WorldCut)
--   WorldCut.preload()                 -- yields while the textures are made
--   WorldCut.play({})                  -- { at: CFrame?, pause: number?, speed: number?, camera: boolean?, done: (() -> ())? }
--   WorldCut.stop()
--
-- The effect draws everything that glows and moves the camera. This module only poses bodies and tells the sword where to be.
-- A pose is a function of time, so any moment can be looked at on its own: WorldCut.play({ pause = 14.6 }).
local Lighting = game:GetService("Lighting")
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local StarterPlayer = game:GetService("StarterPlayer")
local Workspace = game:GetService("Workspace")

local WorldCut = { playing = nil :: (() -> ())? }

local LENGTH = 19.6
local FLOOR = -3
local AWAY = CFrame.new(0, 0, 60) -- the close-up is filmed there; the same as AWAY in make_effect.py
local CLOSE_FROM, CLOSE_TO = 16.68, 17.34

local V = Vector3.new

local Tear = require(script:WaitForChild("Tear"))

-- Poses: directions of the limbs seen from the body, -Z is forward and +X is right.
--   yaw, lean   turn of the whole body, in degrees (yaw to the left, lean forward)
--   blade       where the sword points while it is in the hand
--   sheath      0 is in the hand, 1 is in the scabbard; out is how far it is pulled out of it, in studs
local IAI = { yaw = 12, lean = 4, right = V(-0.74, -0.42, -0.52), left = V(-0.72, -0.68, 0.10), legR = V(0.10, -1, -0.22), legL = V(-0.12, -1, 0.26), head = 0, blade = V(0, 1, 0), sheath = 1, out = 0 }

local function change(base, changes)
	local new = table.clone(base)
	for key, value in changes do
		new[key] = value
	end
	return new
end

local DRAWN = change(IAI, { yaw = 4, lean = -4, right = V(0.88, 0.22, -0.30), left = V(-0.52, -0.22, -0.80), blade = V(0.82, 0.55, -0.12), sheath = 0 })
local TURNED = change(DRAWN, { yaw = -78, lean = 0, right = V(0.10, 0.88, -0.42), left = V(-0.25, -0.95, 0.1), blade = V(-0.10, 0.82, -0.55), legR = V(0.1, -1, 0.30), legL = V(-0.1, -1, -0.30) })
local RAISED = change(DRAWN, { yaw = 0, lean = 6, right = V(0.86, 0.42, -0.25), left = V(-0.55, -0.82, 0.05), blade = V(0.62, 0.78, -0.12), legR = V(0.46, -1, 0.12), legL = V(-0.40, -1, -0.06) })
local LOWERED = change(RAISED, { lean = 10, right = V(0.84, -0.50, -0.20), blade = V(0.80, -0.38, -0.46), legR = V(0.55, -1, 0.14), legL = V(-0.46, -1, -0.08) })
local RETURN = change(IAI, { yaw = 22, lean = 12, legR = V(0.42, -1, 0.05), legL = V(-0.30, -1, 0), out = 1.6 })
local CLOSEUP = change(IAI, { yaw = 6, lean = 0, out = 0.6, right = V(-0.74, -0.13, -0.56) }) -- the hand follows the handle
local SHUT = change(CLOSEUP, { out = 0, right = IAI.right })
local CROUCH = change(IAI, { yaw = 26, lean = 20, legR = V(0.50, -1, 0.10), legL = V(-0.28, -1, -0.04) })
local STANDING = change(IAI, { yaw = 0, lean = 0, right = V(0.30, -1, 0), left = V(-0.30, -1, 0), legR = V(0, -1, 0), legL = V(0, -1, 0) })

-- time, pose: from each one to the next. Two poses with the same time are a cut.
local ACTS = {
	{ 0, IAI }, { 7.64, IAI }, { 7.74, DRAWN }, { 8.30, change(DRAWN, { lean = -7 }) }, { 8.76, DRAWN },
	{ 8.76, TURNED }, { 9.25, TURNED }, { 9.52, RAISED }, { 10.70, RAISED }, { 10.86, LOWERED }, { 15.30, change(LOWERED, { lean = 13 }) },
	{ 15.75, RETURN }, { CLOSE_FROM, RETURN }, { CLOSE_FROM, CLOSEUP }, { 16.95, change(CLOSEUP, { out = 0.4, right = V(-0.74, -0.22, -0.55) }) }, { 17.14, SHUT },
	{ CLOSE_TO, SHUT }, { CLOSE_TO, CROUCH }, { 18.30, CROUCH }, { 18.95, STANDING }, { LENGTH, STANDING },
}

-- Where the targets stand, how they turn, and how far the closing cut throws them.
local TARGETS = {
	{ beyond = true, at = V(-23.7, 0, -14), yaw = 188, throw = V(3, 7.5, 5), spin = V(70, 30, 95) },
	{ at = V(-8.6, 0, -36), yaw = 176, throw = V(2, 5.0, 9), spin = V(-60, 20, -80) },
	{ at = V(13, 0, -26), yaw = 168, throw = V(4.5, 6.5, 2), spin = V(40, -30, -110) },
}
local THROWN, LANDED = 17.52, 18.42
local BEHIND = 8.76 -- from here on the camera stands behind the caster

local MOUTH = V(-0.95, -0.55, -0.70) -- of the scabbard, seen from the body
local HANG = V(-0.84, -0.52, 0.28).Unit -- where the scabbard points
local HANG_LOW = V(-0.34, -0.80, 0.50).Unit

-- Bodies -------------------------------------------------------------------------------------------

local joints -- parents before children: { parent part, child part, offset, inverse offset, limb }
local LIMBS = { LeftUpperArm = "left", RightUpperArm = "right", LeftUpperLeg = "legL", RightUpperLeg = "legR", Head = "head" }

local function readJoints(rig: Instance)
	local all = {}
	for _, joint in rig:GetDescendants() do
		if joint:IsA("AnimationConstraint") then
			table.insert(all, { (joint.Attachment0 :: Attachment).Parent.Name, (joint.Attachment1 :: Attachment).Parent.Name, joint.Attachment0.CFrame, joint.Attachment1.CFrame:Inverse() })
		elseif joint:IsA("Motor6D") then
			table.insert(all, { (joint.Part0 :: BasePart).Name, (joint.Part1 :: BasePart).Name, joint.C0, joint.C1:Inverse() })
		end
	end
	local open, list = { "HumanoidRootPart" }, {}
	while #open > 0 do
		local name = table.remove(open, 1)
		for _, joint in all do
			if joint[1] == name then
				joint[5] = LIMBS[joint[2]]
				table.insert(list, joint)
				table.insert(open, joint[2])
			end
		end
	end
	return list
end

local function newBody(name: string)
	local rig = StarterPlayer:FindFirstChild("StarterCharacter") or error("WorldCut needs the white StarterCharacter")
	joints = joints or readJoints(rig)
	local model, parts = Instance.new("Model"), {}
	model.Name = name
	for _, part in rig:GetChildren() do
		if part:IsA("BasePart") then
			local copy = part:Clone()
			for _, child in copy:GetChildren() do
				if not child:IsA("SpecialMesh") and not child:IsA("SurfaceAppearance") then
					child:Destroy()
				end
			end
			if copy:IsA("MeshPart") then
				copy.TextureID = "" -- no face
			end
			copy.Anchored, copy.CanCollide, copy.CanTouch, copy.CanQuery = true, false, false, false
			copy.Parent = model
			parts[copy.Name] = copy
		end
	end
	model.PrimaryPart = parts.HumanoidRootPart
	return { model = model, parts = parts }
end

-- The shortest turn that makes something that hangs down point along `direction`.
local function hang(direction: Vector3): CFrame
	local to = direction.Unit
	local axis = V(0, -1, 0):Cross(to)
	if axis.Magnitude < 1e-4 then
		return if to.Y < 0 then CFrame.identity else CFrame.Angles(math.pi, 0, 0)
	end
	return CFrame.fromAxisAngle(axis.Unit, math.acos(math.clamp(-to.Y, -1, 1)))
end

-- A frame at `position` whose +Y points along `direction`, with +X as close to `right` as it gets.
local function along(position: Vector3, direction: Vector3, right: Vector3): CFrame
	local y = direction.Unit
	local x = right - y * right:Dot(y)
	x = if x.Magnitude < 1e-3 then y:Cross(V(0, 0, 1)).Unit else x.Unit
	return CFrame.fromMatrix(position, x, y)
end

local function lowest(part: BasePart, at: CFrame): number
	local half = part.Size / 2
	return at.Y - math.abs(at.RightVector.Y) * half.X - math.abs(at.UpVector.Y) * half.Y - math.abs(at.LookVector.Y) * half.Z
end

-- Puts a body on the floor (or `lift` above it) and returns where its root is.
local function put(body, at: CFrame, turn: CFrame, pose, lift: number): CFrame
	local frames = { HumanoidRootPart = turn }
	local low = math.huge
	for _, joint in joints do
		local bend = CFrame.identity
		local limb = joint[5]
		if limb == "head" then
			bend = CFrame.Angles(math.rad(-pose.lean), math.rad(pose.head), 0)
		elseif limb == "legL" or limb == "legR" then
			bend = CFrame.Angles(math.rad(pose.lean), 0, 0) * hang(pose[limb]) -- the lean is for the upper body
		elseif limb then
			bend = hang(pose[limb])
		end
		local frame = frames[joint[1]] * joint[3] * bend * joint[4]
		frames[joint[2]] = frame
		low = math.min(low, lowest(body.parts[joint[2]], frame))
	end
	local up = at * CFrame.new(0, FLOOR + lift - low, 0)
	for name, frame in frames do
		body.parts[name].CFrame = up * frame
	end
	return up * turn
end

-- The world above the cut -------------------------------------------------------------------------

-- How that world has slipped at a moment, seen from the scene, and how wide the cut is open.
local function displaced(time: number): (CFrame?, number)
	local rows = Tear.rows
	local first, last = rows[1][1], rows[#rows][1]
	if time < first or time >= last then
		return nil, 0
	end
	local at = (time - first) / (last - first) * (#rows - 1)
	local a, b = rows[math.floor(at) + 1], rows[math.min(math.floor(at) + 2, #rows)]
	local function now(i: number): number
		return a[i] + (b[i] - a[i]) * (at % 1)
	end
	local lifted = CFrame.new(Tear.eye) * CFrame.fromAxisAngle(Tear.right, math.rad(now(4))) * CFrame.new(-Tear.eye)
	return lifted * CFrame.new(Tear.right * -now(2) - V(0, now(3), 0)), now(5)
end

-- While the world is cut, two halves take the place of the floor: one ends at the upper edge of the cut as the camera sees it,
-- and the other one begins there, displaced. A half is a wedge that lies on its side, with its slope along the edge, and two
-- blocks behind it. They have the material and the squares of the floor, so it is still the same ground.
local REACH, DEEP, THICK = 900, 1000, 0.2

local function newHalf(floor: BasePart)
	local squares = nil
	for _, child in floor:GetChildren() do
		if child:IsA("Texture") and child.Face == Enum.NormalId.Top then
			squares = child
		end
	end
	local parts = {}
	for i, class in { "WedgePart", "Part", "Part" } do
		local part = Instance.new(class)
		part.Name, part.Material, part.MaterialVariant, part.Color = "TornFloor", floor.Material, floor.MaterialVariant, floor.Color
		part.Reflectance, part.TopSurface, part.BottomSurface = floor.Reflectance, Enum.SurfaceType.Smooth, Enum.SurfaceType.Smooth
		part.Anchored, part.CanCollide, part.CanTouch, part.CanQuery, part.CastShadow = true, false, false, false, false
		if squares then
			local copy = squares:Clone()
			copy.Face = if i == 1 then Enum.NormalId.Right else Enum.NormalId.Top
			copy.Parent = part
		end
		parts[i] = part
	end
	return { parts = parts, squares = squares }
end

-- Lays a half so that it ends where the floor of `world` meets the plane through the eye with the normal `n`, on the side to
-- which n points (side 1) or on the other one (side -1). `near` is a point close to the middle of the edge.
local function lay(ground, half, world: CFrame, eye: Vector3, n: Vector3, side: number, near: Vector3)
	local floor, squares = ground.floor, half.squares
	local top = world * floor.CFrame * CFrame.new(0, floor.Size.Y / 2, 0)
	-- From here on in the frame of the floor's top: X, Z and nothing else.
	local e, m = top:PointToObjectSpace(eye), top:VectorToObjectSpace(n)
	local inward = V(m.X, 0, m.Z).Unit * side
	-- So that no leg of the wedge gets a length of zero.
	inward = V(if math.abs(inward.X) < 1e-3 then 1e-3 else inward.X, 0, if math.abs(inward.Z) < 1e-3 then 1e-3 else inward.Z).Unit
	local spot = top:PointToObjectSpace(near) * V(1, 0, 1)
	spot -= V(m.X, 0, m.Z) * ((spot - e):Dot(m) / (m.X * m.X + m.Z * m.Z))
	local along = V(-inward.Z, 0, inward.X)
	local a, b = spot - along * REACH, spot + along * REACH
	local corner = V(a.X, 0, b.Z) -- the right angle of the wedge, inside the half
	if (corner - spot):Dot(inward) < 0 then
		corner = V(b.X, 0, a.Z)
	end
	local sx, sz = -math.sign(inward.X), -math.sign(inward.Z) -- from the corner to the ends of the edge
	local lx, lz = math.abs(a.X - b.X), math.abs(a.Z - b.Z)

	local wedge, across, behind = half.parts[1], half.parts[2], half.parts[3]
	local center = corner + V(sx * lx, 0, sz * lz) / 2 - V(0, THICK / 2, 0)
	local turned = sx == sz -- the slope must rise along Y, and X must point up
	local y, z
	if turned then
		wedge.Size = V(THICK, lx, lz)
		y, z = V(sx, 0, 0), V(0, 0, -sz)
	else
		wedge.Size = V(THICK, lz, lx)
		y, z = V(0, 0, sz), V(-sx, 0, 0)
	end
	wedge.CFrame = top * CFrame.fromMatrix(center, V(0, 1, 0), y, z)

	local more = math.min(DEEP, 2000 - lz)
	across.Size = V(DEEP, THICK, lz + more)
	local acrossAt = corner + V(-sx * DEEP / 2, -THICK / 2, sz * (lz - more) / 2)
	across.CFrame = top * CFrame.new(acrossAt)
	behind.Size = V(lx, THICK, DEEP)
	local behindAt = corner + V(sx * lx / 2, -THICK / 2, -sz * DEEP / 2)
	behind.CFrame = top * CFrame.new(behindAt)

	if squares then
		-- Where the squares of the floor begin. On the top of a part they are counted from its lowest X and its highest Z.
		local u, v = squares.StudsPerTileU, squares.StudsPerTileV
		local x0, z0 = squares.OffsetStudsU - floor.Size.X / 2, squares.OffsetStudsV + floor.Size.Z / 2
		for _, block in { { across, acrossAt }, { behind, behindAt } } do
			local part, at = block[1], block[2]
			local texture = part:FindFirstChildOfClass("Texture")
			texture.OffsetStudsU = (x0 - (at.X - part.Size.X / 2)) % u
			texture.OffsetStudsV = (z0 - (at.Z + part.Size.Z / 2)) % v
		end
		-- On its side they are counted from the ends of Z (U) and of Y (V).
		local texture = wedge:FindFirstChildOfClass("Texture")
		local endX, endZ = corner.X + sx * lx, corner.Z -- the highest Y is at the end of the edge, the highest Z in the corner
		if turned then
			texture.StudsPerTileU, texture.StudsPerTileV = v, u
			texture.OffsetStudsU, texture.OffsetStudsV = ((z0 - endZ) * -sz) % v, ((x0 - endX) * sx) % u
		else
			texture.StudsPerTileU, texture.StudsPerTileV = u, v
			texture.OffsetStudsU = ((x0 - corner.X) * -sx + u / 2) % u
			texture.OffsetStudsV = ((z0 - corner.Z - sz * lz) * sz) % v
		end
	end
	for _, part in half.parts do
		part.Parent = ground.folder
	end
end

local function layGround(ground, at: CFrame, time: number)
	local slip, wide = displaced(time)
	local camera = Workspace.CurrentCamera
	local cut = slip and not (time >= CLOSE_FROM and time < CLOSE_TO)
	ground.floor.LocalTransparencyModifier = if cut then 1 else 0
	for _, child in ground.floor:GetChildren() do
		if child:IsA("Decal") then
			child.LocalTransparencyModifier = if cut then 1 else 0
		end
	end
	if not cut then
		for _, half in ground.halves do
			for _, part in half.parts do
				part.Parent = nil
			end
		end
		return
	end
	local eye = camera.CFrame.Position
	local n = (at * (Tear.from + Tear.upFrom * wide) - eye):Cross(at * (Tear.to + Tear.upTo * wide) - eye).Unit
	if n:Dot(at:VectorToWorldSpace(Tear.upTo)) < 0 then
		n = -n -- to the world above
	end
	local near = at * Tear.kink
	lay(ground, ground.halves[1], CFrame.identity, eye, n, -1, near)
	lay(ground, ground.halves[2], at * slip * at:Inverse(), eye, n, 1, near)
end

-- Poses in time ------------------------------------------------------------------------------------

local function mix(a, b, share: number)
	if typeof(a) == "Vector3" then
		local v = a.Unit:Lerp(b.Unit, share)
		return if v.Magnitude < 0.05 then b else v.Unit
	end
	return a + (b - a) * share
end

local function poseAt(time: number)
	for i = #ACTS - 1, 1, -1 do
		local from, to = ACTS[i], ACTS[i + 1]
		if time >= from[1] and to[1] > from[1] then
			local share = math.clamp((time - from[1]) / (to[1] - from[1]), 0, 1)
			share = share * share * (3 - 2 * share)
			local now = {}
			for key, value in from[2] do
				now[key] = mix(value, to[2][key], share)
			end
			return now
		end
	end
	return ACTS[1][2]
end

local cast

local function getCast()
	if not cast then
		cast = { hero = newBody("Swordsman"), targets = {}, sword = Instance.new("Model") }
		for i in TARGETS do
			cast.targets[i] = newBody(`Target{i}`)
		end
		cast.sword.Name = "Sword"
		for _, name in { "HumanoidRootPart", "RightHand", "UpperTorso" } do -- the effect `katana` hangs on these
			local part = Instance.new("Part")
			part.Name, part.Size, part.Transparency = name, V(0.1, 0.1, 0.1), 1
			part.Anchored, part.CanCollide, part.CanTouch, part.CanQuery, part.CastShadow = true, false, false, false, false
			part.Parent = cast.sword
			cast.sword.PrimaryPart = cast.sword.PrimaryPart or part
		end
	end
	return cast
end

local function pose(time: number, at: CFrame)
	local all = getCast()
	local now = poseAt(time)
	local place = if time >= CLOSE_FROM and time < CLOSE_TO then at * AWAY else at
	local breath = math.sin(time * 2.2) * 0.8
	local root = put(all.hero, place, CFrame.Angles(0, math.rad(now.yaw), 0) * CFrame.Angles(math.rad(-now.lean - breath), 0, 0), now, 0)
	-- The scabbard hangs more steeply once he stands.
	local low = math.clamp((time - 18.3) / 0.65, 0, 1)
	local scabbard = root * along(MOUTH, HANG:Lerp(HANG_LOW, low), V(0, 1, 0.4))
	local hand = all.hero.parts.RightHand.CFrame
	local held = along(hand.Position + hand.UpVector * -0.1, root:VectorToWorldSpace(now.blade), root:VectorToWorldSpace(V(0, 1, 0.3)))
	local put_ = scabbard * CFrame.new(0, -0.52 - now.out, 0)
	all.sword.HumanoidRootPart.CFrame = root
	all.sword.UpperTorso.CFrame = scabbard
	all.sword.RightHand.CFrame = held:Lerp(put_, now.sheath)
	for i, target in TARGETS do
		-- The camera flies through their places before it is behind the caster.
		all.targets[i].model.Parent = if time >= BEHIND then all.hero.model.Parent else nil
		local share = math.clamp((time - THROWN) / (LANDED - THROWN), 0, 1)
		local air = 4 * share * (1 - share)
		local turn = CFrame.Angles(0, math.rad(target.yaw), 0)
		if air > 0 then
			local s = target.spin * math.sin(share * math.pi)
			turn *= CFrame.Angles(math.rad(s.X), math.rad(s.Y), math.rad(s.Z))
		end
		local arms = V(1, -1.6 + 2.2 * air, 0)
		local world = if target.beyond then at * (displaced(time) or CFrame.identity) else at
		put(all.targets[i], world * CFrame.new(target.at + V(target.throw.X, 0, target.throw.Z) * air), turn,
			{ lean = 0, head = 0, right = arms, left = V(-arms.X, arms.Y, 0), legR = V(0.4 * air, -1, 0), legL = V(-0.4 * air, -1, 0) }, target.throw.Y * air)
	end
end

-- Playing ------------------------------------------------------------------------------------------

local loaded = {}
local ground = nil -- the floor and the two halves that take its place

local function effect(name: string)
	if not loaded[name] then
		local module = ReplicatedStorage:WaitForChild("Snowflake"):WaitForChild(name)
		loaded[name] = require(module:WaitForChild("Runtime")).new(module, require(module:WaitForChild("Data")))
	end
	return loaded[name]
end

local function dropGround()
	for _, half in if ground then ground.halves else {} do
		for _, part in half.parts do
			part:Destroy()
		end
	end
	ground = nil
end

-- The floor under the scene, if it is a plain block. Small or unseen parts, such as a spawn, are no floor.
local function floorBelow(at: CFrame): BasePart?
	local params = RaycastParams.new()
	params.FilterType = Enum.RaycastFilterType.Exclude
	local character = Players.LocalPlayer and Players.LocalPlayer.Character
	if character then
		params:AddToFilter(character)
	end
	for _ = 1, 10 do
		local hit = Workspace:Raycast(at.Position, V(0, -20, 0), params)
		if not hit then
			return nil
		end
		local part = hit.Instance
		if part:IsA("Part") and part.Transparency < 1 and math.min(part.Size.X, part.Size.Z) >= 100 then
			return part
		end
		params:AddToFilter(part)
	end
	return nil
end

function WorldCut.preload(at: CFrame?)
	getCast()
	local floor = floorBelow(at or CFrame.new(0, 3, 0))
	if not ground or ground.floor ~= floor then
		if ground then
			dropGround()
		end
		ground = if floor then { floor = floor, halves = { newHalf(floor), newHalf(floor) } } else nil
	end
	effect("world_cut"):preload()
	effect("katana"):preload()
end

function WorldCut.stop()
	if WorldCut.playing then
		WorldCut.playing()
	end
end

-- Gives back the memory of the textures and meshes. The next `preload` makes them again.
function WorldCut.unload()
	WorldCut.stop()
	for name, made in loaded do
		made:destroy()
		loaded[name] = nil
	end
	dropGround()
	if cast then
		cast.hero.model:Destroy()
		cast.sword:Destroy()
		for _, target in cast.targets do
			target.model:Destroy()
		end
		cast = nil
	end
end

-- The light in the film is always the same: the scene turns until the sun stands at the left of the swordsman.
local function sunlit(at: CFrame): CFrame
	local sun = Lighting:GetSunDirection()
	if sun.Y <= 0 or V(sun.X, 0, sun.Z).Magnitude < 0.05 then
		return at
	end
	return CFrame.new(at.Position) * CFrame.Angles(0, math.atan2(sun.X, sun.Z) - math.atan2(-1, 0.15), 0)
end

function WorldCut.play(options)
	WorldCut.stop()
	local o = options or {}
	WorldCut.preload(o.at)
	local at: CFrame = sunlit(o.at or CFrame.new(0, 3, 0))
	local speed, pause = o.speed or 1, o.pause
	local all = getCast()
	local folder = Instance.new("Folder")
	folder.Name, folder.Parent = "WorldCut", Workspace
	local time = pause or 0
	pose(time, at)
	if ground then
		ground.folder = folder
	end
	all.hero.model.Parent, all.sword.Parent = folder, folder
	-- Weather of the reference: thin clouds on a sky that leans to turquoise. Both leave with the scene.
	local grade = Instance.new("ColorCorrectionEffect")
	grade.Name, grade.TintColor, grade.Contrast, grade.Saturation = "WorldCutGrade", Color3.fromRGB(240, 255, 242), 0.05, -0.12
	grade.Parent = Lighting
	-- Smooth, dark things would show the blue sky instead of the void.
	local mirror, exposure = Lighting.EnvironmentSpecularScale, Lighting.ExposureCompensation
	Lighting.EnvironmentSpecularScale, Lighting.ExposureCompensation = 0, exposure + 0.35
	-- The pictures bring their own glow. Bloom turns the thin white edges into rows of blinking dots at low graphics levels.
	local blooms = {}
	for _, bloom in Lighting:GetChildren() do
		if bloom:IsA("BloomEffect") and bloom.Enabled then
			bloom.Enabled = false
			table.insert(blooms, bloom)
		end
	end
	local clouds = nil
	if not Workspace.Terrain:FindFirstChildOfClass("Clouds") then
		clouds = Instance.new("Clouds")
		clouds.Cover, clouds.Density, clouds.Color = 0.50, 0.22, Color3.new(1, 1, 1)
		clouds.Parent = Workspace.Terrain
	end
	-- The player's own character steps aside; the swordsman takes its place.
	local character = Players.LocalPlayer and Players.LocalPlayer.Character
	local root = character and character:FindFirstChild("HumanoidRootPart")
	local held = root and root.Anchored
	if root then
		root.Anchored = true
	end
	local function hide(amount: number)
		for _, part in if character then character:GetDescendants() else {} do
			if part:IsA("BasePart") or part:IsA("Decal") then
				part.LocalTransparencyModifier = amount
			end
		end
	end
	hide(1)
	local film = effect("world_cut"):play(at, {
		speed = speed,
		time = pause,
		pause = pause,
		camera = o.camera,
		stepped = function(now: number) -- the edge of the ground depends on where the camera is in the end
			if ground then
				layGround(ground, at, now)
			end
		end,
	})
	local sword = effect("katana"):play(all.sword)
	local step = "WorldCutPose"
	local ended = false
	local function finish()
		if ended then
			return
		end
		ended = true
		WorldCut.playing = nil
		RunService:UnbindFromRenderStep(step)
		sword.stop()
		film.stop()
		all.hero.model.Parent, all.sword.Parent = nil, nil
		for _, target in all.targets do
			target.model.Parent = nil
		end
		if ground then
			layGround(ground, at, math.huge)
		end
		folder:Destroy()
		grade:Destroy()
		Lighting.EnvironmentSpecularScale, Lighting.ExposureCompensation = mirror, exposure
		for _, bloom in blooms do
			bloom.Enabled = true
		end
		if clouds then
			clouds:Destroy()
		end
		hide(0)
		if root then
			root.Anchored = held
		end
		if o.done then
			o.done()
		end
	end
	RunService:BindToRenderStep(step, Enum.RenderPriority.Last.Value, function(dt)
		if not pause then
			time += dt * speed -- the same steps as the effect, so both stay together
		end
		if time >= LENGTH then
			finish()
		else
			pose(time, at)
			hide(1)
		end
	end)
	WorldCut.playing = finish
end

return WorldCut
