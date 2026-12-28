--!nonstrict
-- Snowflake Animation player. Plays one baked motion on a character, starts its effects and shows its weapon.
local AnimationClipProvider = game:GetService("AnimationClipProvider")
local RunService = game:GetService("RunService")

local Motion = {}
Motion.__index = Motion

local HIDDEN = "Snowflake" -- marker for effects and the trail

function Motion.new(module: Instance, data)
	return setmetatable({ module = module, data = data, duration = data.duration }, Motion)
end

-- The motion as Roblox's own object, for example to save or upload it.
function Motion:clip(): KeyframeSequence
	local data = self.data
	local sequence = Instance.new("KeyframeSequence")
	sequence.Name = data.name
	sequence.Loop = data.loop
	sequence.Priority = Enum.AnimationPriority[data.priority]
	sequence.AuthoredHipHeight = data.hip_height
	for _, frame in data.frames do
		local keyframe = Instance.new("Keyframe")
		keyframe.Time = frame.time
		local root = Instance.new("Pose")
		root.Name = "HumanoidRootPart"
		root.Weight = 0
		root.Parent = keyframe
		local poses = { HumanoidRootPart = root }
		for i, joint in data.joints do
			local at = if i == 1 then frame.root else { 0, 0, 0 }
			local q = (i - 1) * 4
			local pose = Instance.new("Pose")
			pose.Name = joint.part
			pose.CFrame = CFrame.new(at[1], at[2], at[3], frame.turns[q + 1], frame.turns[q + 2], frame.turns[q + 3], frame.turns[q + 4])
			pose.EasingStyle = Enum.PoseEasingStyle.Linear
			pose.Parent = poses[joint.parent]
			poses[joint.part] = pose
		end
		for _, marker in data.markers do
			if math.abs(marker.time - frame.time) < 1e-4 then
				local mark = Instance.new("KeyframeMarker")
				mark.Name = marker.name
				mark.Value = marker.value
				mark.Parent = keyframe
			end
		end
		keyframe.Parent = sequence
	end
	return sequence
end

function Motion:id(): string
	if not self.animationId then
		if self.data.asset then
			self.animationId = self.data.asset
		elseif RunService:IsStudio() then
			-- Works only in Studio, and needs no upload.
			self.animationId = AnimationClipProvider:RegisterAnimationClip(self:clip())
		else
			error(`The animation "{self.data.name}" is not uploaded. Upload its .rbxmx and put the asset id into the motion file.`)
		end
	end
	return self.animationId
end

function Motion:load(character: Model): AnimationTrack
	local humanoid = character:FindFirstChildOfClass("Humanoid") or character:FindFirstChildOfClass("AnimationController")
	assert(humanoid, `{character.Name} has no Humanoid`)
	assert(not humanoid:IsA("Humanoid") or humanoid.RigType == Enum.HumanoidRigType.R15, "This animation needs an R15 character")
	local animator = humanoid:FindFirstChildOfClass("Animator") or humanoid:WaitForChild("Animator", 5)
	assert(animator, `{character.Name} has no Animator`)
	local animation = Instance.new("Animation")
	animation.Name = self.data.name
	animation.AnimationId = self:id()
	local track = animator:LoadAnimation(animation)
	track.Priority = Enum.AnimationPriority[self.data.priority]
	track.Looped = self.data.loop
	return track
end

-- The effects that belong to the motion. They sit next to this module.
function Motion:effects()
	if not self.loaded then
		self.loaded = {}
		for i, entry in self.data.effects do
			local module = self.module.Parent:WaitForChild(entry.module, 5)
			assert(module, `The effect {entry.module} is missing next to {self.module.Name}`)
			self.loaded[i] = require(module)
		end
	end
	return self.loaded
end

-- Loads everything, so that the first play does not wait.
function Motion:preload()
	self:id()
	for _, effect in self:effects() do
		effect:preload()
	end
end

-- Puts a simple weapon into the right hand, with a trail that `play` switches on during the swing.
function Motion:hold(character: Model): Model?
	if not self.data.weapon then
		return nil
	end
	local old = character:FindFirstChild("SnowflakeWeapon")
	if old then
		old:Destroy()
	end
	local hand = character:WaitForChild("RightHand") :: BasePart
	local grip = hand:FindFirstChild("RightGripAttachment")
	local base = if grip then grip.CFrame else CFrame.new(0, -0.15, 0) * CFrame.Angles(-math.pi / 2, 0, 0)
	local colors = { handle = Color3.fromRGB(84, 56, 38), guard = Color3.fromRGB(196, 158, 74), blade = Color3.fromRGB(205, 220, 240) }
	local model = Instance.new("Model")
	model.Name = "SnowflakeWeapon"
	for _, box in self.data.weapon do
		local part = Instance.new("Part")
		part.Name = box.name
		part.Size = Vector3.new(box.size[1], box.size[2], box.size[3])
		part.Color = colors[box.name]
		part.Material = if box.name == "handle" then Enum.Material.Wood else Enum.Material.Metal
		part.CanCollide = false
		part.CanTouch = false
		part.CanQuery = false
		part.Massless = true
		part.CFrame = hand.CFrame * base * CFrame.new(box.at[1], box.at[2], box.at[3])
		part.Parent = model
		local weld = Instance.new("Weld")
		weld.Part0 = hand
		weld.Part1 = part
		weld.C0 = base * CFrame.new(box.at[1], box.at[2], box.at[3])
		weld.Parent = part
		if box.name == "blade" then
			local ends = {}
			for i, y in { box.size[2] * 0.5, -box.size[2] * 0.1 } do
				local attachment = Instance.new("Attachment")
				attachment.Position = Vector3.new(0, y, 0)
				attachment.Parent = part
				ends[i] = attachment
			end
			local trail = Instance.new("Trail")
			trail.Name = "Swing"
			trail.Attachment0 = ends[1]
			trail.Attachment1 = ends[2]
			trail.Lifetime = 0.16
			trail.LightEmission = 0.8
			trail.FaceCamera = false
			trail.Color = ColorSequence.new(Color3.fromRGB(214, 240, 255), Color3.fromRGB(110, 180, 255))
			trail.Transparency = NumberSequence.new(0.25, 1)
			trail.Enabled = false
			trail.Parent = part
		end
	end
	model.Parent = character
	return model
end

function Motion:play(character: Model, options: { speed: number?, fade: number?, effects: boolean? }?)
	options = options or {}
	local speed = options.speed or 1
	local track = self:load(character)
	local running, connections = {}, {}
	local playing = { track = track }
	local weapon = character:FindFirstChild("SnowflakeWeapon")
	local trail = weapon and weapon:FindFirstChild("Swing", true)
	local effects = if options.effects ~= false and RunService:IsClient() then self:effects() else nil

	table.insert(
		connections,
		track:GetMarkerReachedSignal(HIDDEN):Connect(function(value: string)
			if value == "trail on" or value == "trail off" then
				if trail then
					trail.Enabled = value == "trail on"
				end
				return
			end
			local i = tonumber(string.match(value, "^effect (%d+)$"))
			local root = character:FindFirstChild("HumanoidRootPart") :: BasePart?
			if i and effects and root then
				local entry = self.data.effects[i]
				local p, r = entry.position, entry.rotation
				local _, yaw = root.CFrame:ToOrientation()
				local at = CFrame.new(root.Position)
					* CFrame.Angles(0, yaw, 0)
					* CFrame.new(p[1], p[2], p[3])
					* CFrame.Angles(math.rad(r[1]), math.rad(r[2]), math.rad(r[3]))
				table.insert(running, effects[i]:play(at, { speed = speed }))
			end
		end)
	)

	function playing.setSpeed(value: number)
		speed = value
		track:AdjustSpeed(value)
		for _, handle in running do
			handle.setSpeed(value)
		end
	end

	-- Ends the movement. Effects that already started finish on their own, unless `effectsToo`.
	function playing.stop(fade: number?, effectsToo: boolean?)
		track:Stop(fade or 0.15)
		if trail then
			trail.Enabled = false
		end
		if effectsToo then
			for _, handle in running do
				handle.stop()
			end
		end
	end

	table.insert(
		connections,
		track.Ended:Connect(function()
			for _, connection in connections do
				connection:Disconnect()
			end
			if trail then
				trail.Enabled = false
			end
			track:Destroy()
		end)
	)
	track:Play(options.fade or 0.1, 1, speed)
	return playing
end

return Motion
