--!nonstrict
-- Snowflake Animation player for anything with a rig. Nothing is uploaded, and it works in the live game.
-- It moves anchored parts by CFrame, jointed models by Motor6D.Transform and skinned meshes by Bone.Transform.
-- Only this computer sees it: run it on every client. It never touches the server, hitboxes or physics.
local RunService = game:GetService("RunService")

local PartMotion = {}
PartMotion.__index = PartMotion
local Moving = {}
Moving.__index = Moving
local Stage = {}
Stage.__index = Stage

local CHANNELS = { "move", "turn", "scale" }
local ONE = Vector3.new(1, 1, 1)
local ZERO = Vector3.zero

local function matches(pattern: string, name: string, nth: number?): boolean
	if string.find(pattern, "#", 1, true) then
		return pattern == `{name}#{nth or 1}` -- the second part with this name
	end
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
	return setmetatable({ module = module, data = data, lists = {}, rigs = {} }, PartMotion)
end

-- One rig of a library that was made by `snowflake animation parts pack`.
function PartMotion:rig(name: string)
	local found = self.rigs[name]
	if not found then
		local rig = self.data.rigs[name]
		if not rig then
			return nil
		end
		local set = self.data.sets[rig.set]
		found = PartMotion.new(self.module, {
			name = name, type = rig.type, scale = rig.scale, height = rig.height, bones = rig.bones, clips = set.clips, sequences = set.sequences,
			unit = true,
		})
		self.rigs[name] = found
	end
	return found
end

-- The tracks of a clip, by bone number. The samples become vectors once and are shared by all rigs.
local function rows(self, name: string)
	local list = self.lists[name]
	if not list then
		list = {}
		local clip = self.data.clips[name]
		clip.vectors = clip.vectors or {}
		for i, bone in self.data.bones do
			local track = clip.tracks[bone.name]
			if track then
				local row = clip.vectors[bone.name]
				if not row then
					row = {}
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
					clip.vectors[bone.name] = row
				end
				table.insert(list, { bone = i, row = row })
			end
		end
		self.lists[name] = list
	end
	return list
end

local function sample(list: { Vector3 }, t: number): Vector3
	local count = #list
	local x = math.clamp(t, 0, 1) * (count - 1)
	local i = math.min(math.floor(x), count - 2)
	return list[i + 1]:Lerp(list[i + 2], x - i)
end

local function ends(joint)
	if joint:IsA("Motor6D") then
		return joint.Part0, joint.Part1, joint.C0, joint.C1
	end
	local a, b = joint.Attachment0, joint.Attachment1
	return joint.Part0 or (a and a.Parent), joint.Part1 or (b and b.Parent), if a then a.CFrame else joint.C0, if b then b.CFrame else joint.C1
end

-- Gives a model whose parts are only welded to its PrimaryPart one joint for each bone, so that it can move while it is held.
local function join(model: Model, core: BasePart, parts, holders)
	local lead = {}
	for _, item in model:GetDescendants() do
		if item:IsA("WeldConstraint") or (item:IsA("Weld") and item.Part0 and item.Part1 and item.Part0:IsDescendantOf(model) and item.Part1:IsDescendantOf(model)) then
			item.Enabled = false
		end
	end
	local at = core.CFrame
	for i, part in parts do
		if part ~= core and part:IsDescendantOf(model) then
			local bone = holders[i]
			local first = lead[bone]
			local joint = Instance.new(if first then "Weld" else "Motor6D")
			joint.Part0, joint.Part1 = first or core, part
			joint.C0 = (if first then first.CFrame else at):ToObjectSpace(part.CFrame)
			joint.Parent = part
			lead[bone] = first or part
		end
	end
end

-- options.pivot: where the model stands, if that is not its own pivot. scale: of the model, if it does not know it (a Tool). join: see above;
-- core is the part that everything hangs on. options.drive: "parts", "joints" or
-- "bones"; found by itself. whole: move it in one piece, for a model that is not the one the rig was made for. height: of the model, in studs. Anchored parts must be in their resting shape now; joints and bones know theirs.
function PartMotion:bind(model: Model, options: any)
	local pivot = nil
	if typeof(options) == "CFrame" then
		pivot, options = options, {}
	end
	options = options or {}
	local data = self.data
	local at = pivot or options.pivot or model:GetPivot()
	local k = if data.scale then (options.scale or model:GetScale()) / data.scale else 1
	local whole = options.whole
	local bones, index = {}, {}
	for i, bone in data.bones do
		bones[i] = { at = Vector3.new(bone.at[1], bone.at[2], bone.at[3]) * k, parent = bone.parent, cf = CFrame.identity, size = ONE }
		index[bone.name] = i
	end
	local function holderOf(name: string, nth: number?): number
		if whole then
			return 1
		end
		for i = #data.bones, 1, -1 do
			for _, pattern in data.bones[i].parts do
				if matches(pattern, name, nth) then
					return i
				end
			end
		end
		return 1
	end
	local moving = setmetatable({
		motion = self, model = model, pivot = at, bones = bones, index = index, unit = k * (if data.unit then (if options.height then options.height / k else data.height or 1) else 1),
		parts = {}, holders = {}, held = {}, offsets = {}, turns = {}, sizes = {}, frames = {}, joints = {}, layers = {}, scaled = false, speed = 1,
		base = nil, before = nil, pair = nil, onMarker = nil, connection = nil, drive = options.drive,
	}, Moving)
	local jointed, skinned, seen, changed = {}, {}, {}, false
	for _, item in model:GetDescendants() do
		if item:IsA("BasePart") then
			table.insert(moving.parts, item)
			seen[item.Name] = (seen[item.Name] or 0) + 1
			local holder = holderOf(item.Name, seen[item.Name])
			table.insert(moving.holders, holder)
			moving.held[item] = holder
			local reach = data.bones[holder].reach
			if reach and (at:ToObjectSpace(item.CFrame).Position - bones[holder].at).Magnitude > (reach * 1.1 + 0.05) * k then
				changed = true -- another part has this name now: the model is newer than the rig
			end
		elseif item:IsA("Motor6D") or item:IsA("AnimationConstraint") then
			table.insert(jointed, item)
		elseif item:IsA("Bone") then
			table.insert(skinned, item)
		end
	end
	if changed then
		for i, item in moving.parts do
			moving.holders[i], moving.held[item] = 1, 1
		end
	end
	moving.whole = changed or whole == true
	if options.join then
		join(model, options.core or model.PrimaryPart, moving.parts, moving.holders)
		jointed = {}
		for _, item in model:GetDescendants() do
			if item:IsA("Motor6D") then
				table.insert(jointed, item)
			end
		end
	end
	moving.drive = moving.drive or (if #skinned > 0 then "bones" elseif #jointed > 0 then "joints" else "parts")
	if moving.drive == "parts" then
		for i, part in moving.parts do
			local rest = at:ToObjectSpace(part.CFrame)
			moving.offsets[i] = rest.Position - bones[moving.holders[i]].at
			moving.turns[i] = rest.Rotation
			moving.sizes[i] = part.Size
			moving.frames[i] = part.CFrame
		end
	elseif moving.drive == "joints" then
		-- The resting place of every part, from the joints alone, because the model may be in any pose now.
		local rest, below = {}, {}
		for _, joint in jointed do
			local a, b, c0, c1 = ends(joint)
			if a and b then
				below[b] = true
				table.insert(moving.joints, { item = joint, a = a, b = b, c0 = c0, c1 = c1 })
			end
		end
		for _, joint in moving.joints do
			if not below[joint.a] and not rest[joint.a] then
				rest[joint.a] = at:ToObjectSpace(joint.a.CFrame)
			end
		end
		for _ = 1, #moving.joints do
			local more = false
			for _, joint in moving.joints do
				if rest[joint.a] and not rest[joint.b] then
					joint.place = rest[joint.a] * joint.c0
					rest[joint.b] = joint.place * joint.c1:Inverse()
					joint.from = if below[joint.a] then moving.held[joint.a] or 1 else 0
					joint.to = moving.held[joint.b] or 1
					more = true
				end
			end
			if not more then
				break
			end
		end
	else
		for _, bone in skinned do
			local to = index[bone.Name] or holderOf(bone.Name)
			local above = bone.Parent
			local place = at:ToObjectSpace(if above:IsA("Bone") then bone.WorldCFrame else above.CFrame * bone.CFrame)
			table.insert(moving.joints, { item = bone, place = place, from = if above:IsA("Bone") then index[above.Name] or holderOf(above.Name) else 0, to = to })
		end
	end
	return moving
end

local function begin(self, name: string, times: number?, speed: number?)
	local clip = self.motion.data.clips[name]
	return { name = name, clip = clip, rows = rows(self.motion, name), time = 0, left = times or 1, speed = speed or 1, weight = 1, fade = 0 }
end

function Moving:has(name: string): boolean
	return self.motion.data.clips[name] ~= nil or self.motion.data.sequences[name] ~= nil
end

-- Plays a clip or a sequence instead of what is playing.
-- add = true puts it on top: recoil over walking. layer = "name" replaces only the bones in `mask` (or those that the clip moves).
-- weight is how strongly a layer counts, 0 to 1.
function Moving:play(name: string, options: any)
	options = options or {}
	local data = self.motion.data
	local steps = data.sequences[name]
	assert(steps or data.clips[name], `{data.name} has no clip or sequence "{name}"`)
	if options.add or options.layer then
		assert(not steps, "A sequence cannot be a layer")
		local layer = begin(self, name, options.times, options.speed)
		layer.key, layer.add, layer.strength = options.layer or name, options.add == true, options.weight or 1
		layer.fade = options.fade or (if options.add then 0 else layer.clip.fade)
		layer.level, layer.target = if layer.fade > 0 then 0 else 1, 1
		layer.endless = layer.clip.loop and not options.times
		if options.mask then
			layer.mask = {}
			for _, bone in options.mask do
				layer.mask[self.index[bone] or 0] = true
			end
		end
		for i, old in self.layers do
			if old.key == layer.key then
				layer.level = if layer.fade > 0 then old.level else 1
				self.layers[i] = layer
				return
			end
		end
		table.insert(self.layers, layer)
		return
	end
	self.pair = nil
	self.steps, self.step_at, self.step_speed = steps, 1, options.speed
	local first = if steps then steps[1].clip else name
	self:_switch(first, if steps then steps[1].times else 1, options.speed, options.fade or (steps and steps[1].fade))
end

-- Mixes two loops, for example standing and walking: amount 0 is only the first, 1 only the second. Call it every frame.
function Moving:blend(first: string, second: string, amount: number)
	local pair = self.pair
	if not pair or pair.a.name ~= first or pair.b.name ~= second then
		pair = { a = begin(self, first), b = begin(self, second) }
		pair.a.endless, pair.b.endless = true, true
		self.pair, self.base, self.before, self.steps = pair, nil, nil, nil
	end
	pair.amount = math.clamp(amount, 0, 1)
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
			local bone = self.index[marker.bone] or 1
			local p = marker.position
			require(module):play(self.pivot * self.bones[bone].cf * CFrame.new(p[1], p[2], p[3]), { speed = self.speed })
		end
	end
	if marker.sound and string.match(marker.sound, "^rbxasset") then
		local sound = Instance.new("Sound")
		sound.SoundId = marker.sound
		sound.PlayOnRemove = true
		sound.Parent = self.model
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
			if (marker.time > from or (from == 0 and marker.time == 0 and not run.begun)) and marker.time <= to then
				table.insert(passed, { marker, run.name })
			end
		end
		run.begun = true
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
			run.time = clip.duration
			return false
		end
		from, rounds, run.begun = 0, rounds + 1, false
	end
end

local move, turn, size = {}, {}, {}
local function mix(run, weight: number, unit: number, mode: string?)
	local t = run.time / run.clip.duration
	for _, entry in run.rows do
		local i, row = entry.bone, entry.row
		if run.mask and not run.mask[i] then
			continue
		end
		local m = if row.move then sample(row.move, t) * unit else ZERO
		local r = if row.turn then sample(row.turn, t) else ZERO
		local s = if row.scale then sample(row.scale, t) else ONE
		if mode == "add" then
			move[i] += m * weight
			turn[i] += r * weight
			size[i] *= ONE:Lerp(s, weight)
		elseif mode == "replace" then
			move[i] = move[i]:Lerp(m, weight)
			turn[i] = turn[i]:Lerp(r, weight)
			size[i] = size[i]:Lerp(s, weight)
		else
			move[i] += m * weight
			turn[i] += r * weight
			size[i] += (s - ONE) * weight
		end
	end
end

-- Moves everything on by dt seconds. `sink` collects the parts of many models for one BulkMoveTo.
function Moving:step(dt: number, pivot: CFrame?, sink: any)
	self.pivot = pivot or self.pivot
	dt *= self.speed
	local passed, unit = {}, self.unit
	for i in self.bones do
		move[i], turn[i], size[i] = ZERO, ZERO, ONE
	end
	local base, pair = self.base, self.pair
	if pair then
		advance(pair.a, dt, passed)
		advance(pair.b, dt, if pair.amount > 0.5 then passed else {})
		mix(pair.a, 1 - pair.amount, unit)
		mix(pair.b, pair.amount, unit)
	elseif base then
		base.endless = base.clip.loop and (not self.steps or self.step_at == #self.steps)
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
			mix(self.before, 1 - base.weight, unit)
		end
		mix(base, base.weight, unit)
	end
	local n = 1
	while n <= #self.layers do
		local layer = self.layers[n]
		if not advance(layer, dt, passed) then
			layer.target = 0
		end
		layer.level = if layer.fade > 0 then math.clamp(layer.level + (if layer.target > 0 then dt else -dt) / layer.fade, 0, 1) else layer.target
		if layer.target == 0 and layer.level <= 0 then
			table.remove(self.layers, n)
		else
			mix(layer, layer.level * layer.strength, unit, if layer.add then "add" else "replace")
			n += 1
		end
	end
	self:_solve(sink)
	for _, found in passed do
		self:_marker(found[1], found[2])
	end
end

function Moving:setWeight(layer: string, weight: number)
	for _, run in self.layers do
		if run.key == layer then
			run.strength = weight
		end
	end
end

-- Fades one layer out.
function Moving:stopLayer(layer: string, fade: number?)
	for _, run in self.layers do
		if run.key == layer then
			run.fade, run.target = fade or run.fade, 0
		end
	end
end

local moved = {}
function Moving:_solve(sink)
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
	if self.drive ~= "parts" then
		moved[0] = CFrame.identity
		for i, bone in self.bones do
			moved[i] = bone.cf * CFrame.new(-bone.at)
		end
		for _, joint in self.joints do
			if joint.place then
				joint.item.Transform = (moved[joint.from] * joint.place):ToObjectSpace(moved[joint.to] * joint.place)
			end
		end
		return
	end
	for i in self.parts do
		local bone = self.bones[self.holders[i]]
		self.frames[i] = self.pivot * bone.cf * CFrame.new(bone.size * self.offsets[i]) * self.turns[i]
	end
	if scaled or self.scaled then -- also once more when it is back to normal
		for i, part in self.parts do
			local s, r = self.bones[self.holders[i]].size, self.turns[i]
			part.Size = self.sizes[i] * Vector3.new((s * r.RightVector).Magnitude, (s * r.UpVector).Magnitude, (s * r.LookVector).Magnitude)
		end
	end
	self.scaled = scaled
	if sink then
		table.move(self.parts, 1, #self.parts, #sink.parts + 1, sink.parts)
		table.move(self.frames, 1, #self.frames, #sink.frames + 1, sink.frames)
	elseif self.model:IsDescendantOf(workspace) then
		workspace:BulkMoveTo(self.parts, self.frames, Enum.BulkMoveMode.FireCFrameChanged)
	else -- in a ViewportFrame
		for i, part in self.parts do
			part.CFrame = self.frames[i]
		end
	end
end

-- The event in which it has to be moved. Joints and bones: after Roblox's own Animator, before physics.
local function eventFor(drive: string)
	return if drive == "parts" then RunService.PreRender else RunService.PreSimulation
end

function Moving:start()
	if not self.connection then
		self.connection = eventFor(self.drive):Connect(function(dt)
			if self.model.Parent then
				self:step(dt)
			end
		end)
	end
	return self
end

-- Ends everything and goes back to the resting shape.
function Moving:stop()
	if self.connection then
		self.connection:Disconnect()
		self.connection = nil
	end
	self.base, self.before, self.steps, self.pair = nil, nil, nil, nil
	table.clear(self.layers)
	self:step(0)
end

-- Moves many things in one go. limit: how many at most, the nearest first. far: studs from the camera, for a lens of 70 degrees, after which they rest;
-- from half of that they get every third frame. Use a smaller limit on phones.
function PartMotion.stage(options: { limit: number?, far: number? }?)
	options = options or {}
	return setmetatable({ list = {}, limit = options.limit or 60, far = options.far or 200, active = 0, frame = 0, sortAt = 0 }, Stage)
end

-- `place` returns the pivot now. It is not needed for jointed models, which are moved by the game.
function Stage:add(moving, place: (() -> CFrame?)?)
	self.list[moving] = { place = place, near = true, slow = false, late = 0, distance = 0 }
	for _, drive in { "parts", "joints" } do
		self[drive] = self[drive] or eventFor(drive):Connect(function(dt)
			self:_step(dt, drive == "parts")
		end)
	end
	self.sortAt = 0
	return moving
end

function Stage:remove(moving)
	if self.list[moving] then
		self.list[moving] = nil
		moving:stop()
	end
end

function Stage:_sort()
	local camera = workspace.CurrentCamera
	local lens = math.tan(math.rad(camera.FieldOfView / 2)) / 0.7 -- a narrow lens shows far things large
	local order = {}
	for moving, entry in self.list do
		if not moving.model.Parent then
			self.list[moving] = nil
			continue
		end
		local at = if moving.drive == "parts" then moving.pivot.Position else moving.model:GetPivot().Position
		entry.distance = (at - camera.CFrame.Position).Magnitude * lens
		table.insert(order, moving)
	end
	table.sort(order, function(a, b)
		return self.list[a].distance < self.list[b].distance
	end)
	self.active = math.min(#order, self.limit)
	for i, moving in order do
		local entry = self.list[moving]
		local near = i <= self.limit and entry.distance <= self.far
		if entry.near and not near then
			entry.rest = true
		end
		entry.near, entry.slow = near, entry.distance > self.far * 0.5
	end
end

function Stage:_step(dt: number, parts: boolean)
	if parts then
		self.frame += 1
		if os.clock() > self.sortAt then
			self.sortAt = os.clock() + 0.25
			self:_sort()
		end
	end
	local sink = { parts = {}, frames = {} }
	local n = 0
	for moving, entry in self.list do
		if (moving.drive == "parts") ~= parts then
			continue
		end
		n += 1
		local place = if entry.place then entry.place() else nil
		if entry.near then
			entry.late += dt
			if not entry.slow or (self.frame + n) % 3 == 0 then
				moving:step(entry.late, place, sink)
				entry.late = 0
			end
		elseif entry.rest or (place and place ~= moving.pivot) then -- once more in its resting shape, and whenever the game moves it
			entry.rest = false
			local held = { moving.base, moving.before, moving.pair, moving.layers }
			moving.base, moving.before, moving.pair, moving.layers = nil, nil, nil, {}
			moving:step(0, place, sink)
			moving.base, moving.before, moving.pair, moving.layers = held[1], held[2], held[3], held[4]
		end
	end
	if #sink.parts > 0 then
		workspace:BulkMoveTo(sink.parts, sink.frames, Enum.BulkMoveMode.FireCFrameChanged)
	end
end

function Stage:destroy()
	for _, drive in { "parts", "joints" } do
		if self[drive] then
			self[drive]:Disconnect()
			self[drive] = nil
		end
	end
	for moving in self.list do
		moving:stop()
	end
	table.clear(self.list)
end

return PartMotion
