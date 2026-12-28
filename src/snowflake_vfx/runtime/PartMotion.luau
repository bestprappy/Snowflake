--!nonstrict
-- Snowflake Animation player for models made of anchored parts. Moves the parts itself, so nothing is uploaded.
local RunService = game:GetService("RunService")

local PartMotion = {}
PartMotion.__index = PartMotion
local Moving = {}
Moving.__index = Moving

local CHANNELS = { "move", "turn", "scale" }
local ONE = Vector3.new(1, 1, 1)

local function matches(pattern: string, name: string): boolean
	local stem, first, last = string.match(pattern, "^(.-)(%d+)%.%.%D*(%d+)$")
	if stem then
		local number = if string.sub(name, 1, #stem) == stem then string.match(string.sub(name, #stem + 1), "^%d+$") else nil
		return number ~= nil and tonumber(number) >= tonumber(first) and tonumber(number) <= tonumber(last)
	end
	local lua = string.gsub(pattern, "[%^%$%(%)%%%.%[%]%+%-]", "%%%0")
	lua = string.gsub(string.gsub(lua, "%*", ".*"), "%?", ".")
	return string.match(name, "^" .. lua .. "$") ~= nil
end

function PartMotion.new(module: Instance, data)
	-- the samples become vectors once, so that playing makes no garbage out of numbers
	for _, clip in data.clips do
		clip.list = {}
		for i, bone in data.bones do
			local track = clip.tracks[bone.name]
			if track then
				local row = { bone = i }
				for _, channel in CHANNELS do
					local samples = track[channel]
					if samples then
						local vectors = table.create(#samples // 3)
						for k = 1, #samples, 3 do
							table.insert(vectors, Vector3.new(samples[k], samples[k + 1], samples[k + 2]))
						end
						row[channel] = vectors
					end
				end
				table.insert(clip.list, row)
			end
		end
	end
	return setmetatable({ module = module, data = data }, PartMotion)
end

local function sample(list: { Vector3 }, t: number): Vector3
	local count = #list
	local x = math.clamp(t, 0, 1) * (count - 1)
	local i = math.min(math.floor(x), count - 2)
	return list[i + 1]:Lerp(list[i + 2], x - i)
end

-- `pivot`: where the model stands now, if that is not its own pivot. Call it while the model is in its resting shape.
function PartMotion:bind(model: Model, pivot: CFrame?)
	local at = pivot or model:GetPivot()
	local bones = {}
	for i, bone in self.data.bones do
		bones[i] = { at = Vector3.new(bone.at[1], bone.at[2], bone.at[3]), parent = bone.parent, cf = CFrame.identity, size = ONE }
	end
	local parts, holders, offsets, turns, sizes, frames = {}, {}, {}, {}, {}, {}
	for _, part in model:GetDescendants() do
		if part:IsA("BasePart") then
			local holder = 1
			for i = #self.data.bones, 1, -1 do
				local found = false
				for _, pattern in self.data.bones[i].parts do
					found = found or matches(pattern, part.Name)
				end
				if found then
					holder = i
					break
				end
			end
			local rest = at:ToObjectSpace(part.CFrame)
			table.insert(parts, part)
			table.insert(holders, holder)
			table.insert(offsets, rest.Position - bones[holder].at)
			table.insert(turns, rest.Rotation)
			table.insert(sizes, part.Size)
			table.insert(frames, part.CFrame)
		end
	end
	return setmetatable({
		motion = self, model = model, pivot = at, bones = bones, parts = parts, holders = holders, offsets = offsets, turns = turns,
		sizes = sizes, frames = frames, base = nil, before = nil, added = {}, scaled = false, speed = 1, onMarker = nil, connection = nil,
	}, Moving)
end

local function begin(self, name: string, times: number?, speed: number?)
	local clip = self.motion.data.clips[name]
	return { name = name, clip = clip, time = 0, left = times or 1, speed = speed or 1, weight = 1, fade = 0 }
end

-- Plays a clip or a sequence. `add` puts it on top of what is playing, for hits and other short reactions.
function Moving:play(name: string, options: { add: boolean?, speed: number?, fade: number? }?)
	options = options or {}
	local data = self.motion.data
	local steps = data.sequences[name]
	assert(steps or data.clips[name], `{data.name} has no clip or sequence "{name}"`)
	if options.add then
		assert(not steps, "A sequence cannot be added on top")
		self.added[name] = begin(self, name, 1, options.speed)
		return
	end
	self.steps, self.step_at, self.step_speed = steps, 1, options.speed
	local first = if steps then steps[1].clip else name
	self:_switch(first, if steps then steps[1].times else 1, options.speed, options.fade or (steps and steps[1].fade))
end

function Moving:_switch(name: string, times: number?, speed: number?, fade: number?)
	self.before = self.base
	self.base = begin(self, name, times, speed)
	self.base.fade = if self.before then fade or self.base.clip.fade else 0
	self.base.weight = if self.base.fade > 0 then 0 else 1
	if self.base.weight == 1 then
		self.before = nil
	end
end

function Moving:_marker(marker, name: string)
	if marker.effect then
		local module = self.motion.module.Parent and self.motion.module.Parent:FindFirstChild(marker.effect)
		if module then
			local bone = 1
			for i, b in self.motion.data.bones do
				if b.name == marker.bone then
					bone = i
				end
			end
			local p = marker.position
			require(module):play(self.pivot * self.bones[bone].cf * CFrame.new(p[1], p[2], p[3]), { speed = self.speed })
		end
	end
	if marker.sound and string.match(marker.sound, "^rbxasset") then
		local sound = Instance.new("Sound")
		sound.SoundId = marker.sound
		sound.PlayOnRemove = true
		sound.Parent = self.parts[1]
		sound:Destroy()
	end
	if self.onMarker then
		self.onMarker(marker, name)
	end
end

-- Moves one playing clip on. Returns false when it is over. Markers that were passed are put into `passed`.
local function advance(run, dt: number, passed): boolean
	local clip = run.clip
	local from = run.time
	run.time += dt * run.speed
	local rounds = 0
	while true do
		local to = math.min(run.time, clip.duration)
		for _, marker in clip.markers do
			if (marker.time > from or (from == 0 and marker.time == 0)) and marker.time <= to then
				table.insert(passed, { marker, run.name })
			end
		end
		if run.time < clip.duration then
			return true
		end
		if run.endless then
			run.time %= clip.duration
			if rounds > 0 then
				return true -- a very long frame: do not repeat markers for every missed round
			end
		elseif run.left > 1 then
			run.left -= 1
			run.time -= clip.duration
		else
			run.over = run.time - clip.duration
			run.time = clip.duration
			return false
		end
		from, rounds = 0, rounds + 1
	end
end

local move, turn, size = {}, {}, {}
local function mix(run, weight: number, add: boolean)
	local t = run.time / run.clip.duration
	for _, row in run.clip.list do
		local i = row.bone
		local m = if row.move then sample(row.move, t) else Vector3.zero
		local r = if row.turn then sample(row.turn, t) else Vector3.zero
		local s = if row.scale then sample(row.scale, t) else ONE
		move[i] += m * weight
		turn[i] += r * weight
		size[i] = if add then size[i] * s else size[i] + (s - ONE) * weight
	end
end

function Moving:step(dt: number, pivot: CFrame?)
	self.pivot = pivot or self.pivot
	dt *= self.speed
	local passed = {}
	local bones = self.motion.data.bones
	for i in bones do
		move[i], turn[i], size[i] = Vector3.zero, Vector3.zero, ONE
	end
	local base = self.base
	if base then
		base.endless = base.clip.loop and not self.steps or (self.steps and self.step_at == #self.steps and base.clip.loop)
		if not advance(base, dt, passed) and self.steps and self.steps[self.step_at + 1] then
			self.step_at += 1
			local step = self.steps[self.step_at]
			self:_switch(step.clip, step.times, self.step_speed, step.fade)
			base = self.base
			base.endless = base.clip.loop and self.step_at == #self.steps
			advance(base, 0, passed)
		end
		if base.weight < 1 then
			base.weight = math.min(1, base.weight + dt / base.fade)
			if base.weight >= 1 then
				self.before = nil
			end
		end
		if self.before then
			if self.before.clip.loop then
				self.before.time = (self.before.time + dt * self.before.speed) % self.before.clip.duration
			end
			mix(self.before, 1 - base.weight, false)
		end
		mix(base, base.weight, false)
	end
	for name, run in self.added do
		if advance(run, dt, passed) then
			mix(run, 1, true)
		else
			self.added[name] = nil
		end
	end
	self:_solve()
	for _, found in passed do
		self:_marker(found[1], found[2])
	end
end

function Moving:_solve()
	local scaled = false
	for i, bone in self.bones do
		local own = CFrame.Angles(math.rad(turn[i].X), math.rad(turn[i].Y), math.rad(turn[i].Z))
		local above = if bone.parent then self.bones[bone.parent] else nil
		if above then
			bone.cf = above.cf * CFrame.new(above.size * (bone.at - above.at) + move[i]) * own
			bone.size = above.size * size[i]
		else
			bone.cf = CFrame.new(bone.at + move[i]) * own
			bone.size = size[i]
		end
		scaled = scaled or bone.size ~= ONE
	end
	for i in self.parts do
		local bone = self.bones[self.holders[i]]
		self.frames[i] = self.pivot * bone.cf * CFrame.new(bone.size * self.offsets[i]) * self.turns[i]
	end
	if scaled or self.scaled then -- also once more when it is back to normal
		for i, part in self.parts do
			local s, r = self.bones[self.holders[i]].size, self.turns[i]
			local z = -r.LookVector
			part.Size = self.sizes[i] * Vector3.new((s * r.RightVector).Magnitude, (s * r.UpVector).Magnitude, (s * z).Magnitude)
		end
	end
	self.scaled = scaled
	workspace:BulkMoveTo(self.parts, self.frames, Enum.BulkMoveMode.FireCFrameChanged)
end

function Moving:start()
	if not self.connection then
		self.connection = RunService.PreRender:Connect(function(dt)
			if self.model.Parent then
				self:step(dt)
			end
		end)
	end
	return self
end

-- Ends everything and puts the parts back into their resting shape.
function Moving:stop()
	if self.connection then
		self.connection:Disconnect()
		self.connection = nil
	end
	self.base, self.before, self.steps = nil, nil, nil
	table.clear(self.added)
	self:step(0)
end

return PartMotion
