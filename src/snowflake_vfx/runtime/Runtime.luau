--!nonstrict
-- Snowflake runtime: plays compiled effect data on the client.
-- Textures and meshes travel inside the module, so nothing has to be uploaded to try an effect. After
-- `snowflake publish` the module names their uploaded copies instead, and sprites become ParticleEmitters.
local AssetService = game:GetService("AssetService")
local ContentProvider = game:GetService("ContentProvider")
local EncodingService = game:GetService("EncodingService")
local GuiService = game:GetService("GuiService")
local HttpService = game:GetService("HttpService")
local Lighting = game:GetService("Lighting")
local Players = game:GetService("Players")
local RunService = game:GetService("RunService")
local Workspace = game:GetService("Workspace")

local ITEM_FIELDS = 14
local TRACK_FIELDS = 8 -- numbers per thing and frame of a simulation: position, rotation, size
-- Roblox only blends soft alpha edges on a mesh when the part itself is slightly transparent.
local MIN_TRANSPARENCY = 0.02

-- Names of a body part in R15 and in R6 rigs. An R6 arm or leg is one long part, so its end is lower down.
local BODY = {
	head = { "Head" },
	torso = { "UpperTorso", "Torso" },
	left_hand = { "LeftHand", "Left Arm" },
	right_hand = { "RightHand", "Right Arm" },
	left_foot = { "LeftFoot", "Left Leg" },
	right_foot = { "RightFoot", "Right Leg" },
}
-- Without an uploaded texture, beams and trails are three plain ribbons that together have a soft edge.
local PLAIN = { { width = 1, opacity = 0.18 }, { width = 0.5, opacity = 0.35 }, { width = 0.18, opacity = 1 } }

local Runtime = {}
Runtime.__index = Runtime

-- Pure helpers, exposed for tests ------------------------------------------------------------------

local function sampleTrack(samples: { number }, t: number, width: number, channel: number): number
	local count = #samples // width
	local x = math.clamp(t, 0, 1) * (count - 1)
	local i = math.min(math.floor(x), count - 2)
	local a = samples[i * width + channel + 1]
	local b = samples[(i + 1) * width + channel + 1]
	return a + (b - a) * (x - i)
end
Runtime.sampleTrack = sampleTrack

-- Offset of a particle from its spawn frame after `age` seconds.
local function particleOffset(layer, items: { number }, base: number, age: number): Vector3
	local travel = age
	if layer.drag > 0 then
		travel = (1 - math.exp(-layer.drag * age)) / layer.drag
	end
	local x = items[base + 3] + items[base + 6] * travel
	local y = items[base + 4] + items[base + 7] * travel - 0.5 * layer.gravity * age * age
	local z = items[base + 5] + items[base + 8] * travel
	if layer.floor then
		y = math.max(y, layer.floor)
	end
	return Vector3.new(x, y, z)
end
Runtime.particleOffset = particleOffset

-- Seconds since a start, and the number of the round. In a loop every start comes again each round.
local function phase(data, elapsed: number): (number, number)
	if data.loop and elapsed >= 0 and elapsed < math.huge then
		local round = math.floor(elapsed / data.duration)
		return elapsed - round * data.duration, round
	end
	return elapsed, 0
end
Runtime.phase = phase

local function layerFrame(layer): CFrame
	return CFrame.new(layer.position[1], layer.position[2], layer.position[3])
		* CFrame.Angles(layer.rotation[1], layer.rotation[2], layer.rotation[3])
end

-- Asset loading ------------------------------------------------------------------------------------

-- Run one step and name it when it fails, because engine errors rarely say which asset they are about.
local function step(what: string, fn, ...)
	local results = table.pack(pcall(fn, ...))
	if not results[1] then
		error(`Snowflake failed while {what}: {results[2]}`, 0)
	end
	return table.unpack(results, 2, results.n)
end

local function need(value, what: string)
	if value == nil then
		error(
			`Snowflake could not create {what}. The device's editable memory budget is full, or the game has not `
				.. `enabled Mesh / Image APIs (Experience Settings > Security).`
		)
	end
	return value
end

local function unpackParts(container: Instance, name: string, count: number): buffer
	local parts = table.create(count)
	for i = 1, count do
		local part = container:WaitForChild(`{name}_{i}`)
		parts[i] = if part:IsA("StringValue") then part.Value else require(part :: ModuleScript)
	end
	local packed = EncodingService:Base64Decode(buffer.fromstring(table.concat(parts)))
	return EncodingService:DecompressBuffer(packed, Enum.CompressionAlgorithm.Zstd)
end

-- Pictures never change after loading, so keep them as static content and free the editable copy: that room is
-- small on phones and shared by everything in the game.
local function freeze(image)
	local result, content = AssetService:CreateDataModelContentAsync(Content.fromObject(image))
	image:Destroy()
	if result ~= Enum.CreateContentResult.Success then
		error(`Roblox could not store the image ({result})`, 0)
	end
	return content
end

local function loadImage(container: Instance, id: string, info)
	local pixels = unpackParts(container, `Texture_{id}`, info.chunks)
	local size = Vector2.new(info.width, info.height)
	local image = need(AssetService:CreateEditableImage({ Size = size }), "an image")
	image:WritePixelsBuffer(Vector2.zero, size, pixels)
	return freeze(image)
end

local function whiteImage()
	local size = Vector2.new(4, 4)
	local pixels = buffer.create(64)
	buffer.fill(pixels, 0, 255)
	local image = need(AssetService:CreateEditableImage({ Size = size }), "an image")
	image:WritePixelsBuffer(Vector2.zero, size, pixels)
	return freeze(image)
end

local function buildMesh(info)
	local editable = need(AssetService:CreateEditableMesh(), "a mesh")
	local vertices, normals, uvs, faces = {}, {}, {}, {}
	for i = 0, #info.uvs // 2 - 1 do
		vertices[i + 1] = editable:AddVertex(
			Vector3.new(info.vertices[i * 3 + 1], info.vertices[i * 3 + 2], info.vertices[i * 3 + 3])
		)
		normals[i + 1] = editable:AddNormal(
			Vector3.new(info.normals[i * 3 + 1], info.normals[i * 3 + 2], info.normals[i * 3 + 3])
		)
		uvs[i + 1] = editable:AddUV(Vector2.new(info.uvs[i * 2 + 1], info.uvs[i * 2 + 2]))
	end
	for i = 1, #info.faces, 3 do
		local a, b, c = info.faces[i], info.faces[i + 1], info.faces[i + 2]
		local face = editable:AddTriangle(vertices[a], vertices[b], vertices[c])
		editable:SetFaceUVs(face, { uvs[a], uvs[b], uvs[c] })
		editable:SetFaceNormals(face, { normals[a], normals[b], normals[c] })
		table.insert(faces, face)
	end
	return editable
end

-- Every editable mesh reserves room for its maximum size: a Studio playtest runs out after about eight of
-- them. So build one at a time, hand its data over as static content, and free the editable copy.
local function bakeMesh(info)
	local editable = buildMesh(info)
	local result, content = AssetService:CreateDataModelContentAsync(Content.fromObject(editable))
	editable:Destroy()
	if result ~= Enum.CreateContentResult.Success then
		error(`Roblox could not store the mesh ({result})`, 0)
	end
	return content
end

-- A copy whose texture coordinates can be edited. It has a fixed size, so it only takes the room it needs.
-- Returns nil when the device has no memory left or the game does not allow Mesh / Image APIs.
local function editableCopy(content, places: boolean?)
	local ok, editable = pcall(function()
		return AssetService:CreateEditableMeshAsync(content, { FixedSize = true })
	end)
	if not ok or not editable then
		return nil, nil
	end
	-- The copy has its own ids, so read the coordinates back instead of assuming an order.
	local uvs = {}
	if places then -- a window needs to know where each coordinate lies
		local known = {}
		for _, face in editable:GetFaces() do
			local vertices = editable:GetFaceVertices(face)
			for i, id in editable:GetFaceUVs(face) do
				if not known[id] then
					known[id] = true
					table.insert(uvs, { id = id, at = editable:GetPosition(vertices[i]), value = editable:GetUV(id) })
				end
			end
		end
		return editable, uvs
	end
	for _, id in editable:GetUVs() do
		table.insert(uvs, { id = id, value = editable:GetUV(id) })
	end
	return editable, uvs
end

-- Everything stands still at a stop, so the moment that is shown falls behind the clock.
local function stopped(data): number
	local seconds = 0
	for _, stop in data.stops or {} do
		seconds += stop.seconds
	end
	return seconds
end

local function story(data, time: number): number
	for _, stop in data.stops or {} do
		if time <= stop.at then
			break
		end
		time = math.max(stop.at, time - stop.seconds)
	end
	return time
end

function Runtime.new(container: Instance, data)
	if data.packed then
		data = HttpService:JSONDecode(buffer.tostring(unpackParts(container, "Data", data.packed)))
	end
	return setmetatable({
		data = data,
		container = container,
		duration = data.duration + stopped(data),
		images = nil,
		editables = {}, -- what destroy has to give back
		meshes = {},
		idle = {},
		active = {},
		shaking = {}, -- camera offset per playing shake
		shot = nil, -- what the camera layers show now
		home = nil, -- the camera as it was before
	}, Runtime)
end

function Runtime:_load()
	if self.images then
		return
	end
	-- Meshes first: each needs a lot of editable memory for a moment, so build them one at a time.
	for id, info in self.data.meshes do
		if info.asset then
			self.meshes[id] = Content.fromUri(info.asset)
		else
			self.meshes[id] = step(`building mesh '{id}'`, bakeMesh, info)
		end
	end
	local images = {}
	for id, info in self.data.textures do
		if info.asset then
			images[id] = Content.fromUri(info.asset)
		else
			images[id] = step(`loading texture '{id}'`, loadImage, self.container, id, info)
		end
	end
	if not self.data.white then
		self.white = whiteImage()
	end
	self.images = images
end

function Runtime:_makePart(layer, meshContent)
	local part = step(`creating the mesh part of '{layer.name}'`, function()
		return AssetService:CreateMeshPartAsync(meshContent, {
			CollisionFidelity = Enum.CollisionFidelity.Box,
			RenderFidelity = Enum.RenderFidelity.Precise,
		})
	end)
	part.Name = layer.name
	part.Anchored = true
	part.CanCollide = false
	part.CanTouch = false
	part.CanQuery = false
	part.CastShadow = false
	part.DoubleSided = true
	local maps = layer.maps or {}
	local surface = step(`creating the surface of '{layer.name}'`, function()
		if self.data.white then
			return self.container:WaitForChild(`Surface_{layer.texture}`):Clone()
		end
		return AssetService:CreateSurfaceAppearanceAsync({
			ColorMap = self.images[layer.texture],
			EmissiveMask = self.white,
			NormalMap = maps.normal and self.images[maps.normal],
			RoughnessMap = maps.roughness and self.images[maps.roughness],
			MetalnessMap = maps.metalness and self.images[maps.metalness],
		})
	end)
	surface.AlphaMode = if layer.solid then Enum.AlphaMode.Overlay else Enum.AlphaMode.Transparency
	surface.Color = Color3.fromRGB(layer.color[1], layer.color[2], layer.color[3])
	surface.EmissiveStrength = layer.brightness
	surface.Parent = part
	return part
end

function Runtime:_makeBillboard(layer)
	local info = self.data.textures[layer.texture]
	local anchor = Instance.new("Attachment")
	anchor.Name = layer.name
	local gui = Instance.new("BillboardGui")
	gui.Adornee = anchor
	gui.LightInfluence = 0
	gui.Brightness = if layer.softer_glow then layer.brightness else math.max(1, layer.brightness)
	gui.ClipsDescendants = false
	gui.StudsOffset = Vector3.new(0, 0, layer.toward or 0)
	gui.Enabled = false
	local label = Instance.new("ImageLabel")
	label.BackgroundTransparency = 1
	label.AnchorPoint = Vector2.new(0.5, 0.5)
	label.Position = UDim2.fromScale(0.5, 0.5)
	label.Size = UDim2.fromScale(1, 1)
	label.ImageColor3 = Color3.fromRGB(layer.color[1], layer.color[2], layer.color[3])
	label.ImageContent = self.images[layer.texture]
	if info.frames > 1 then
		label.ImageRectSize = Vector2.new(info.width / info.cols, info.height / info.rows)
	end
	label.Parent = gui
	gui.Parent = anchor
	return { anchor = anchor, gui = gui, label = label, info = info }
end

-- A keypoint is { time, value, envelope? }.
local function numberSequence(points): NumberSequence
	local keys = table.create(#points)
	for i, point in points do
		keys[i] = NumberSequenceKeypoint.new(point[1], point[2], point[3] or 0)
	end
	return NumberSequence.new(keys)
end

-- Emitters sit on attachments of the root part, which stands at the effect's origin.
function Runtime:_makeEmitter(layer, spec, root)
	local info = self.data.textures[layer.texture]
	local anchor = Instance.new("Attachment")
	anchor.Name = layer.name
	local frame = layerFrame(layer)
		* CFrame.new(spec.position[1], spec.position[2], spec.position[3])
		* CFrame.Angles(spec.tilt[1], 0, spec.tilt[2])
	local emitter = Instance.new("ParticleEmitter")
	emitter.Enabled = false -- the timeline calls Emit
	emitter.Texture = info.asset
	emitter.Color = ColorSequence.new(Color3.fromRGB(layer.color[1], layer.color[2], layer.color[3]))
	emitter.Brightness = math.max(1, layer.brightness)
	emitter.LightInfluence = 0
	emitter.LightEmission = layer.additive or 0
	emitter.ZOffset = layer.toward or 0
	emitter.LockedToPart = layer.locked == true
	emitter.EmissionDirection = Enum.NormalId.Top
	emitter.Lifetime = NumberRange.new(spec.life[1], spec.life[2])
	emitter.Speed = NumberRange.new(spec.speed[1], spec.speed[2])
	emitter.SpreadAngle = Vector2.new(spec.spread, spec.spread)
	emitter.Rotation = NumberRange.new(spec.rotation[1], spec.rotation[2])
	emitter.RotSpeed = NumberRange.new(spec.spin[1], spec.spin[2])
	emitter.Drag = layer.emit_drag
	emitter.Acceleration = Vector3.new(0, -layer.gravity, 0)
	emitter.Size = numberSequence(spec.size)
	emitter.Transparency = numberSequence(spec.fade)
	if info.frames > 1 then
		emitter.FlipbookLayout = Enum.ParticleFlipbookLayout.Custom
		emitter.FlipbookSizeX = info.cols
		emitter.FlipbookSizeY = info.rows
		emitter.FlipbookMode = Enum.ParticleFlipbookMode.OneShot
	end
	emitter.Parent = anchor
	anchor.Parent = root
	return { emitter = emitter, anchor = anchor, frame = frame, times = spec.times, next = 1, round = 0 }
end

-- A Beam or Trail between two attachments.
function Runtime:_makeRibbons(class: string, layer, root)
	local info = self.data.textures[layer.texture]
	local asset = info and info.asset
	local out = {}
	for i, look in if asset then { { width = 1, opacity = 1 } } else PLAIN do
		local ends = { Instance.new("Attachment"), Instance.new("Attachment") }
		for _, anchor in ends do
			anchor.Name = layer.name
			anchor.Parent = root
		end
		local ribbon = Instance.new(class) :: any
		ribbon.Attachment0, ribbon.Attachment1 = ends[1], ends[2]
		ribbon.Color = ColorSequence.new(Color3.fromRGB(layer.color[1], layer.color[2], layer.color[3]))
		ribbon.Brightness = math.max(1, layer.brightness)
		ribbon.LightInfluence = 0
		ribbon.LightEmission = 1
		ribbon.Enabled = false
		if asset then
			ribbon.Texture = asset
		else
			local color = layer.palette or self.data.palette
			ribbon.Color = ColorSequence.new(
				Color3.fromRGB(color[1], color[2], color[3])
					:Lerp(Color3.new(1, 1, 1), (i - 1) / 2)
			)
		end
		if class == "Beam" then
			ribbon.FaceCamera = true
			ribbon.Segments = layer.segments
			ribbon.CurveSize0, ribbon.CurveSize1 = layer.curves[1], layer.curves[2]
			ribbon.TextureMode = Enum.TextureMode.Wrap
			ribbon.TextureLength = layer.texture_length
			ribbon.TextureSpeed = layer.texture_speed
			ribbon.Transparency = NumberSequence.new(1 - look.opacity)
		else
			ribbon.FaceCamera = layer.face_camera
			ribbon.Lifetime = layer.length
			ribbon.MinLength = 0.05
			ribbon.TextureMode = Enum.TextureMode.Stretch
			ribbon.Transparency = NumberSequence.new(1 - look.opacity, 1)
			ribbon.WidthScale = numberSequence({ { 0, 0.3 }, { 0.12, 1 }, { 1, 0 } })
		end
		ribbon.Parent = root
		out[i] = { ribbon = ribbon, ends = ends, width = look.width }
	end
	return out
end

-- A rig holds every instance that one playback needs. Finished rigs are reused.
function Runtime:_makeRig()
	self:_load()
	local folder = Instance.new("Folder")
	folder.Name = `Snowflake_{self.data.name}`
	-- Attachments need a part; this one carries every billboard and light.
	local root = Instance.new("Part")
	root.Name = "Root"
	root.Size = Vector3.new(0.05, 0.05, 0.05)
	root.Transparency = 1
	root.Anchored = true
	root.CanCollide = false
	root.CanTouch = false
	root.CanQuery = false
	root.CastShadow = false
	root.Parent = folder

	local slots = {}
	for index, layer in self.data.layers do
		local slot: any = { layer = layer }
		if layer.kind == "mesh" then
			local content = self.meshes[layer.mesh]
			if layer.sweep or layer.surface or layer.window then
				-- It edits texture coordinates, so it cannot share its mesh with other playbacks.
				slot.editable, slot.uvs = editableCopy(content, layer.window ~= nil)
				if slot.editable then
					table.insert(self.editables, slot.editable)
					if layer.surface then
						slot.vertices = {}
						for _, id in slot.editable:GetVertices() do
							table.insert(slot.vertices, {id = id, value = slot.editable:GetPosition(id)})
						end
					end
					content = Content.fromObject(slot.editable)
				end
			end
			slot.part = self:_makePart(layer, content)
			slot.size = slot.part.Size
		elseif layer.emit then
			slot.emitters = {}
			for i, spec in layer.emit do
				slot.emitters[i] = self:_makeEmitter(layer, spec, root)
			end
		elseif layer.kind == "particles" then
			slot.items = {}
			local template = if layer.mesh then self:_makePart(layer, self.meshes[layer.mesh]) else nil
			for i = 1, #layer.items // ITEM_FIELDS do
				if template then
					local part = if i == 1 then template else template:Clone()
					slot.items[i] = { part = part, size = part.Size }
				else
					local board = self:_makeBillboard(layer)
					board.anchor.Parent = root
					slot.items[i] = board
				end
			end
		elseif layer.kind == "take" then
			slot.items = {}
			if layer.meshes then
				-- One part per frame, or one per moving piece.
				local templates = {}
				for i = 1, layer.things or #layer.meshes do
					local id = layer.meshes[(i - 1) % #layer.meshes + 1]
					local template = templates[id]
					local part = if template then template:Clone() else self:_makePart(layer, self.meshes[id])
					templates[id] = part
					local center = self.data.meshes[id].center
					slot.items[i] = { part = part, size = part.Size, center = Vector3.new(center[1], center[2], center[3]) }
				end
			else
				for i = 1, layer.things do
					local board = self:_makeBillboard(layer)
					board.anchor.Parent = root
					slot.items[i] = board
				end
			end
		elseif layer.kind == "light" then
			local anchor = Instance.new("Attachment")
			anchor.Name = layer.name
			local light = Instance.new("PointLight")
			light.Color = Color3.fromRGB(layer.color[1], layer.color[2], layer.color[3])
			light.Range = layer.range
			light.Shadows = false
			light.Enabled = false
			light.Parent = anchor
			anchor.Parent = root
			slot.anchor = anchor
			slot.light = light
		elseif layer.kind == "beam" then
			slot.ribbons = self:_makeRibbons("Beam", layer, root)
		elseif layer.kind == "trail" then
			slot.ribbons = self:_makeRibbons("Trail", layer, root)
		elseif layer.kind == "sound" then
			local sound = Instance.new("Sound")
			sound.Name = layer.name
			sound.SoundId = layer.sound
			sound.Volume = layer.volume
			sound.Parent = root
			slot.sound = sound
			slot.heard = -1
		end
		slots[index] = slot
	end
	local track
	if self.data.soundtrack then
		track = Instance.new("Sound")
		track.Name = "Soundtrack"
		track.SoundId = self.data.soundtrack
		track.Looped = self.data.loop
		track.Volume = 1
		track.RollOffMinDistance = 30
		track.Parent = root
	end
	return { folder = folder, root = root, slots = slots, track = track }
end

-- Playback -----------------------------------------------------------------------------------------

local function setTransparency(part, opacity: number)
	part.Transparency = math.max(MIN_TRANSPARENCY, 1 - opacity)
end

-- How far a layer with a `move` track is from its position.
local function moved(layer, t: number): Vector3
	local track = layer.move
	return if track
		then Vector3.new(sampleTrack(track, t, 3, 0), sampleTrack(track, t, 3, 1), sampleTrack(track, t, 3, 2))
		else Vector3.zero
end

-- Deform from immutable rest positions, so scrubbing or pooling cannot accumulate drift.
local function updateFabric(slot, surface, t)
	local phase = t * 2 * math.pi * surface.flow
	for _, vertex in slot.vertices do
		local p = vertex.value
		local u = p.X / surface.width
		local v = math.clamp(0.5 - p.Y / surface.height, 0, 1)
		local angle = phase + u * 6 + v * 4
		local rip = math.clamp((t - surface.tear - 0.23 * (1 - v)) * 5, 0, 1)
		local edge = math.max(0, 1 - math.abs(u) * 2)
		local dx = math.sign(p.X) * surface.width * 0.22 * rip * v * edge
		dx += v * edge * (0.23 * math.sin(v * 26) + 0.1 * math.sin(v * 43))
		local dz = surface.bend * v * (math.sin(angle) + u * math.cos(phase))
		slot.editable:SetPosition(vertex.id, p + Vector3.new(dx, v * 0.24 * math.cos(angle), dz))
	end
	for _, uv in slot.uvs do
		slot.editable:SetUV(uv.id, Vector2.new(uv.value.X, uv.value.Y * 0.6 + 0.2 + 0.2 * math.sin(phase)))
	end
end

local function updateMesh(rig, slot, info, t: number, dim: number)
	local layer = slot.layer
	if t < 0 or t >= 1 then
		slot.part.Parent = nil
		return
	end
	local scale = Vector3.new(
		sampleTrack(layer.scale, t, 3, 0),
		sampleTrack(layer.scale, t, 3, 1),
		sampleTrack(layer.scale, t, 3, 2)
	)
	local center = Vector3.new(info.center[1], info.center[2], info.center[3])
	local frame = slot.origin * layerFrame(layer)
	if layer.demo_only and rig.targets then slot.part.Parent = nil return end
	if layer.hop and rig.targets then
		local target = rig.targets[layer.hop]
		local source = if layer.hop == 1 then rig.root else rig.targets[layer.hop - 1]
		if not target or not target.Parent or not source or not source.Parent then
			slot.part.Parent = nil
			return
		end
		if layer.span then
			local delta = target.Position - source.Position
			if delta.Magnitude < 0.01 then slot.part.Parent = nil return end
			local up = if math.abs(delta.Unit.Y) > 0.99 then Vector3.xAxis else Vector3.yAxis
			frame = CFrame.lookAt(source.Position, target.Position, up)
			scale *= Vector3.new(1, 1, delta.Magnitude / layer.span)
		else
			frame = CFrame.new(target.Position)
		end
	end
	slot.part.Size = slot.size * scale:Max(Vector3.one * 0.001)
	local spin, opacity = sampleTrack(layer.spin, t, 1, 0), sampleTrack(layer.opacity, t, 1, 0) * dim
	if layer.sweep and layer.arc and not slot.editable then
		-- Without a mesh to edit, turn the whole blade by the angle its texture would have moved. It then
		-- also shows beyond the ends of its arc, so let it fade in.
		spin -= (1 - 2 * sampleTrack(layer.sweep, t, 1, 0)) * layer.arc
		opacity *= math.min(1, t / 0.2)
	end
	local pitch = if layer.pitch then sampleTrack(layer.pitch, t, 1, 0) else 0
	local rest = frame
	frame = rest * CFrame.new(moved(layer, if layer.hop and rig.targets then 0 else t)) * CFrame.Angles(pitch, spin, 0)
	slot.part.CFrame = frame * CFrame.new(center * scale)
	if layer.solid and opacity >= 0.999 then
		slot.part.Transparency = 0 -- anything more is drawn with the see-through things, and hides those behind its middle
	else
		setTransparency(slot.part, opacity)
	end
	if layer.window and slot.editable then
		slot.seen = { rest = rest, frame = frame, center = center, scale = scale, age = t * layer.life } -- for lookThrough
	elseif slot.vertices then
		updateFabric(slot, layer.surface, t)
	elseif slot.editable then
		local shift = 1 - 2 * sampleTrack(layer.sweep, t, 1, 0)
		for _, uv in slot.uvs do
			-- Clamping parks the hidden part of the arc on the texture's transparent first and last columns.
			slot.editable:SetUV(uv.id, Vector2.new(math.clamp(uv.value.X + shift, 0, 1), uv.value.Y))
		end
	end
	slot.part.Parent = rig.folder
end

-- Puts the texture of a window where the lines of sight from the camera meet it, so that it seems to lie behind the surface.
-- On a flat surface this is exact, because it only moves and stretches the picture. Needs the final camera of the frame.
local function lookThrough(slot, eye: Vector3)
	local seen, window = slot.seen, slot.layer.window
	slot.seen = nil
	local frame = seen.frame
	local base = if window.hold == "world" then seen.rest else frame
	local from = base:PointToObjectSpace(eye)
	local sizeX, sizeZ = window.size[1], window.size[2]
	local shape = window.hold == "shape"
	if shape then
		sizeX, sizeZ = sizeX * math.max(seen.scale.X, 0.001), sizeZ * math.max(seen.scale.Z, 0.001)
	end
	local c, s = math.cos(window.turn * seen.age), math.sin(window.turn * seen.age)
	local driftX, driftZ = window.drift[1] * seen.age, window.drift[2] * seen.age
	local wholeU, wholeV
	for _, uv in slot.uvs do
		local p = (uv.at + seen.center) * seen.scale
		if window.hold == "world" then
			p = base:PointToObjectSpace(frame * p)
		end
		local hit = (p - from) * (window.depth / math.max(math.abs(from.Y - p.Y), 0.01))
		if shape then -- its own coordinates, which follow the edges of the mesh
			hit += Vector3.new((uv.value.X - 0.5) * window.extent[1], 0, (uv.value.Y - 0.5) * window.extent[2]) * seen.scale
		else
			hit += p
		end
		local u = (hit.X * c - hit.Z * s - driftX) / sizeX + 0.5
		local v = (hit.X * s + hit.Z * c - driftZ) / sizeZ + 0.5
		wholeU, wholeV = wholeU or math.floor(u), wholeV or math.floor(v)
		slot.editable:SetUV(uv.id, Vector2.new(u - wholeU, v - wholeV))
	end
end

local function updateParticles(data, rig, slot, time: number, dim: number)
	local layer = slot.layer
	local inner = layerFrame(layer)
	local items = layer.items
	for i, item in slot.items do
		local base = (i - 1) * ITEM_FIELDS
		local age, round = phase(data, time - items[base + 1])
		local t = age / items[base + 2]
		local visible = t >= 0 and t < 1
		if not visible then
			item.origin = nil
			if item.part then
				item.part.Parent = nil
			else
				item.gui.Enabled = false
			end
			continue
		end
		-- A particle stays in the world where it was born, unless it is locked to the character.
		if layer.locked or not item.origin or item.round ~= round then
			item.origin, item.round = slot.origin, round
		end
		local frame = item.origin * inner
		local offset = particleOffset(layer, items, base, age) + moved(layer, t)
		local size = items[base + 9]
		local angle = items[base + 13] + items[base + 14] * age
		local opacity = sampleTrack(layer.opacity, t, 1, 0) * dim
		local sx = sampleTrack(layer.scale, t, 3, 0) * size
		local sy = sampleTrack(layer.scale, t, 3, 1) * size
		if item.part then
			local sz = sampleTrack(layer.scale, t, 3, 2) * size
			local axis = Vector3.new(items[base + 10], items[base + 11], items[base + 12])
			item.part.Size = item.size * Vector3.new(sx, sy, sz):Max(Vector3.one * 0.001)
			local pivot = layer.pivot
			item.part.CFrame = frame
				* CFrame.new(offset)
				* CFrame.fromAxisAngle(axis, angle)
				* (if pivot then CFrame.new(pivot[1] * sx, pivot[2] * sy, pivot[3] * sz) else CFrame.identity)
			setTransparency(item.part, opacity)
			item.part.Parent = rig.folder
		else
			item.anchor.WorldPosition = (frame * CFrame.new(offset)).Position
			item.gui.Size = UDim2.fromScale(sx, sy)
			item.label.Rotation = math.deg(angle)
			item.label.ImageTransparency = 1 - opacity
			local info = item.info
			if info.frames > 1 then
				local f = math.min(math.floor(t * info.frames), info.frames - 1)
				item.label.ImageRectOffset =
					Vector2.new((f % info.cols) * info.width / info.cols, (f // info.cols) * info.height / info.rows)
			end
			item.gui.Enabled = true
		end
	end
end

local function hideItem(item)
	if item.part then
		item.part.Parent = nil
	else
		item.gui.Enabled = false
	end
end

-- A recorded simulation: one mesh after the other, or things that follow their tracks.
local function updateTake(rig, slot, t: number, dim: number)
	local layer = slot.layer
	local items = slot.items
	if t < 0 or t >= 1 then
		for _, item in items do
			hideItem(item)
		end
		return
	end
	local scale = Vector3.new(
		sampleTrack(layer.scale, t, 3, 0),
		sampleTrack(layer.scale, t, 3, 1),
		sampleTrack(layer.scale, t, 3, 2)
	):Max(Vector3.one * 0.001)
	local opacity = sampleTrack(layer.opacity, t, 1, 0) * dim
	local frame = slot.origin
		* layerFrame(layer)
		* CFrame.new(moved(layer, t))
		* CFrame.Angles(0, sampleTrack(layer.spin, t, 1, 0), 0)
	local transparency = if layer.solid and opacity >= 0.999 then 0 else math.max(MIN_TRANSPARENCY, 1 - opacity)
	local played = t / (layer.played or 1)
	local at = (if played < 1 then (played * layer.repeats) % 1 else 1) * layer.frames
	local now = math.min(math.floor(at), layer.frames - 1)
	if not layer.things then
		for i, item in items do
			if i ~= now + 1 then
				hideItem(item)
			end
		end
		local item = items[now + 1]
		item.part.Size = item.size * scale
		item.part.CFrame = frame * CFrame.new(item.center * scale)
		item.part.Transparency = transparency
		item.part.Parent = rig.folder
		return
	end
	local after = if layer.closed then (now + 1) % layer.frames else math.min(now + 1, layer.frames - 1)
	local share = at - now
	local tracks = layer.tracks
	for i, item in items do
		local a = (now * layer.things + i - 1) * TRACK_FIELDS
		local b = (after * layer.things + i - 1) * TRACK_FIELDS
		if tracks[a + 8] <= 0 or tracks[b + 8] <= 0 then
			hideItem(item)
			continue
		end
		local function mix(k: number): number
			return tracks[a + k] + (tracks[b + k] - tracks[a + k]) * share
		end
		local position = Vector3.new(mix(1), mix(2), mix(3)) * scale
		local size = mix(8)
		if item.part then
			local x, y, z, w = mix(4), mix(5), mix(6), mix(7)
			local length = math.sqrt(x * x + y * y + z * z + w * w)
			local grown = scale * size
			item.part.Size = item.size * grown
			item.part.CFrame = frame
				* CFrame.new(position.X, position.Y, position.Z, x / length, y / length, z / length, w / length)
				* CFrame.new(item.center * grown)
			item.part.Transparency = transparency
			item.part.Parent = rig.folder
		else
			item.anchor.WorldPosition = (frame * CFrame.new(position)).Position
			item.gui.Size = UDim2.fromScale(size * scale.X, size * scale.Y)
			item.label.ImageTransparency = 1 - opacity
			item.gui.Enabled = true
		end
	end
end

local function updateEmitters(data, slot, time: number, speed: number, dim: number, ending: boolean)
	for _, item in slot.emitters do
		if time == math.huge then
			item.emitter:Clear()
			item.next, item.round = 1, 0
			continue
		end
		item.anchor.WorldCFrame = slot.origin * item.frame
		item.emitter.TimeScale = math.clamp(speed, 0, 1)
		item.emitter.LocalTransparencyModifier = 1 - dim
		local due = 0
		while item.times[item.next] and item.times[item.next] + item.round * data.duration <= time do
			item.next += 1
			due += 1
			if data.loop and item.next > #item.times then
				item.next = 1
				item.round += 1
			end
		end
		if due > 0 and not ending then
			item.emitter:Emit(due)
		end
	end
end

local function updateLight(slot, t: number, dim: number)
	local layer = slot.layer
	local visible = t >= 0 and t < 1
	slot.light.Enabled = visible
	if visible then
		slot.anchor.WorldPosition = (slot.origin * layerFrame(layer) * CFrame.new(moved(layer, t))).Position
		slot.light.Brightness = layer.brightness * sampleTrack(layer.opacity, t, 1, 0) * dim
	end
end

local function updateBeam(slot, t: number, dim: number)
	local layer = slot.layer
	local visible = t >= 0 and t < 1
	for _, item in slot.ribbons do
		item.ribbon.Enabled = visible
		if visible then
			local frame = slot.origin * layerFrame(layer)
			for i, anchor in item.ends do
				local point, turn = layer.points[i], layer.turns[i]
				anchor.WorldCFrame = frame * CFrame.new(point[1], point[2], point[3]) * CFrame.Angles(0, turn[1], turn[2])
			end
			local scale = sampleTrack(layer.scale, t, 3, 0) * item.width
			item.ribbon.Width0, item.ribbon.Width1 = layer.width[1] * scale, layer.width[2] * scale
			item.ribbon.LocalTransparencyModifier = 1 - sampleTrack(layer.opacity, t, 1, 0) * dim
		end
	end
end

local function updateTrail(slot, t: number, round: number, dim: number, hidden: boolean)
	local layer = slot.layer
	local visible = t >= 0 and t < 1
	local frame = slot.origin * layerFrame(layer)
	for _, item in slot.ribbons do
		if hidden then
			item.ribbon:Clear()
		end
		if visible then
			local x, y, z = sampleTrack(layer.path, t, 3, 0), sampleTrack(layer.path, t, 3, 1), sampleTrack(layer.path, t, 3, 2)
			for i, anchor in item.ends do
				local side = (if i == 1 then 1 else -1) * item.width
				anchor.WorldPosition =
					(frame * CFrame.new(x + layer.edge[1] * side, y + layer.edge[2] * side, z + layer.edge[3] * side)).Position
			end
			if item.round ~= round and not layer.closed then
				item.ribbon:Clear() -- the point jumped back to its beginning
			end
			item.round = round
		end
		-- Switching a trail off lets its tail run out by itself.
		item.ribbon.Enabled = visible
		item.ribbon.LocalTransparencyModifier = 1 - dim
	end
end

local function updateSound(slot, age: number, round: number, speed: number?)
	if age == math.huge then
		slot.sound:Stop()
		slot.heard = -1
	elseif age >= 0 and slot.heard < round and speed and speed > 0 then
		slot.heard = round
		slot.sound.PlaybackSpeed = slot.layer.pitch * math.clamp(speed, 0.2, 2)
		slot.sound:Play()
	end
end

-- The one file that holds all designed sounds. It runs along with the effect: slower, paused, or from partway through.
-- The silence of a stop is part of the file.
local function updateTrack(rig, time: number, speed: number, dim: number)
	local track = rig.track
	if not track then
		return
	end
	track.Volume = math.clamp(dim, 0, 1)
	if speed <= 0 then
		if rig.sounding and not rig.held then
			rig.held = true
			track:Pause()
		end
		return
	end
	track.PlaybackSpeed = speed
	if not rig.sounding then
		rig.sounding = true
		-- A film is heard like music. Anything else sounds from where it is.
		local film = false
		for _, slot in rig.slots do
			film = film or slot.layer.kind == "camera"
		end
		track.Parent = if film and rig.cinematic then rig.folder else rig.root
		track:Play()
		rig.tuned = -math.huge
	elseif rig.held then
		track:Resume()
	end
	rig.held = false
	-- It may load late or drift, so bring it back to the picture. Not too often, because every jump can be heard.
	local length = track.TimeLength
	if length > 0 and math.abs(time - rig.tuned) > 0.5 then
		local wanted = time % length
		local off = math.abs(track.TimePosition - wanted)
		if math.min(off, length - off) > 0.1 then
			track.TimePosition = wanted
			rig.tuned = time
		end
	end
end

-- Offsets the camera after the game placed it and takes the offset back before it is placed again, because the
-- default camera continues from where it finds itself.
local function shakeCamera(self)
	local before, shaken = nil, nil
	RunService:BindToRenderStep("SnowflakeShakeUndo", Enum.RenderPriority.Camera.Value - 1, function()
		local camera = Workspace.CurrentCamera
		if before and camera and camera.CFrame == shaken then
			camera.CFrame = before
		end
		before = nil
		if not next(self.shaking) then
			RunService:UnbindFromRenderStep("SnowflakeShakeUndo")
			RunService:UnbindFromRenderStep("SnowflakeShake")
			self.shakes = false
		end
	end)
	RunService:BindToRenderStep("SnowflakeShake", Enum.RenderPriority.Camera.Value + 1, function()
		local camera = Workspace.CurrentCamera
		if camera and next(self.shaking) and not self.home then -- a cinematic shakes by itself
			before = camera.CFrame
			local at = before
			for _, offset in self.shaking do
				at *= offset
			end
			camera.CFrame = at
			shaken = camera.CFrame
		end
	end)
end

function Runtime:_updateShake(slot, t: number, time: number, dim: number)
	local layer = slot.layer
	local camera = Workspace.CurrentCamera
	if t < 0 or t >= 1 or not camera or GuiService.ReducedMotionEnabled then
		self.shaking[slot] = nil
		return
	end
	local distance = (camera.CFrame.Position - slot.origin.Position).Magnitude
	local amount = sampleTrack(layer.opacity, t, 1, 0) * dim * math.clamp(1 - distance / layer.range, 0, 1)
	local x = time * layer.frequency
	local function noise(k: number): number
		return math.clamp(math.noise(x, k * 17.3, 0.5) * 2, -1, 1) * amount
	end
	self.shaking[slot] = CFrame.new(noise(1) * layer.strength, noise(2) * layer.strength, 0)
		* CFrame.Angles(noise(3) * layer.turn, noise(4) * layer.turn, noise(5) * layer.turn)
	if not self.shakes then
		self.shakes = true
		shakeCamera(self)
	end
end

-- A cinematic camera. It is only for the player who wears the effect, not for everybody who sees it.
function Runtime:_updateCamera(rig, slot, t: number, dim: number)
	local layer = slot.layer
	local camera = Workspace.CurrentCamera
	if not camera then
		return
	end
	if t < 0 or t >= 1 or not rig.cinematic then
		return
	end
	if not self.home then
		self.home = { kind = camera.CameraType, view = camera.FieldOfView, at = camera.CFrame }
		camera.CameraType = Enum.CameraType.Scriptable
	end
	local frame = slot.origin * layerFrame(layer)
	local function point(track): Vector3
		return frame * Vector3.new(sampleTrack(track, t, 3, 0), sampleTrack(track, t, 3, 1), sampleTrack(track, t, 3, 2))
	end
	local eye, target = point(layer.path), point(layer.look_at)
	-- Looking straight down, the way forward is the top of the picture.
	local up = if math.abs((target - eye).Unit.Y) > 0.9999 then frame.LookVector else Vector3.yAxis
	local at, view = CFrame.lookAt(eye, target, up), sampleTrack(layer.view, t, 1, 0)
	local age, share = t * layer.life, dim
	if layer.blend[1] > 0 then
		share = math.min(share, age / layer.blend[1])
	end
	if layer.blend[2] > 0 then
		share = math.min(share, (layer.life - age) / layer.blend[2])
	end
	if share < 1 then
		share = share * share * (3 - 2 * share)
		at, view = self.home.at:Lerp(at, share), self.home.view + (view - self.home.view) * share
	end
	self.shot = { rig = rig, at = at, view = view }
end

-- Shows what the camera layers of a rig asked for, or gives the camera back when they are over.
function Runtime:_film(rig)
	local shot, home = self.shot, self.home
	local camera = Workspace.CurrentCamera
	if shot and shot.fresh ~= false and shot.rig == rig then
		shot.fresh = false
		local at = shot.at
		for _, offset in self.shaking do
			at *= offset
		end
		camera.CFrame, camera.FieldOfView = at, shot.view
	elseif home and shot and shot.rig == rig then
		self.home, self.shot = nil, nil
		camera.CameraType, camera.FieldOfView = home.kind, home.view
		if home.kind == Enum.CameraType.Scriptable then
			camera.CFrame = home.at
		end
	end
end

-- Takes the light out of the world. Effects shine by themselves and keep their colors.
local DRAINED = { Brightness = 0, EnvironmentDiffuseScale = 0, EnvironmentSpecularScale = 0 }

function Runtime:_updateWorld(slot, t: number, dim: number)
	local layer = slot.layer
	local amount = if t >= 0 and t < 1 then sampleTrack(layer.amount, t, 1, 0) * dim else 0
	local before = slot.before
	if amount <= 0 then
		if before then
			slot.before = nil
			for name, value in before.light do
				Lighting[name] = value
			end
			if before.made then
				before.air:Destroy()
			else
				for name, value in before.haze do
					before.air[name] = value
				end
			end
		end
		return
	end
	local color = Color3.fromRGB(layer.color[1], layer.color[2], layer.color[3])
	if not before then
		local light = { Ambient = Lighting.Ambient, OutdoorAmbient = Lighting.OutdoorAmbient }
		for name in DRAINED do
			light[name] = Lighting[name]
		end
		-- The haze of the air covers the sky, which has its own light.
		local air = Lighting:FindFirstChildOfClass("Atmosphere")
		local made = air == nil
		if not air then
			air = Instance.new("Atmosphere")
			air.Density, air.Haze, air.Glare = 0, 0, 0
			air.Parent = Lighting
		end
		before = { light = light, air = air, made = made, haze = {
			Density = air.Density, Haze = air.Haze, Glare = air.Glare, Color = air.Color, Decay = air.Decay,
		} }
		slot.before = before
	end
	for name, value in DRAINED do
		Lighting[name] = before.light[name] + (value - before.light[name]) * amount
	end
	Lighting.Ambient = before.light.Ambient:Lerp(color, amount)
	Lighting.OutdoorAmbient = before.light.OutdoorAmbient:Lerp(color, amount)
	local air, haze = before.air, before.haze
	local dark = Color3.new(color.R * 0.5, color.G * 0.5, color.B * 0.5)
	air.Density = haze.Density + (0.45 - haze.Density) * amount
	air.Haze = haze.Haze + (10 - haze.Haze) * amount
	air.Glare = haze.Glare * (1 - amount)
	air.Color, air.Decay = haze.Color:Lerp(dark, amount), haze.Decay:Lerp(dark, amount)
end

-- Where an effect that plays on something is now, or nil once that thing is gone.
local function targetFrame(target): CFrame?
	if typeof(target) ~= "Instance" then
		return target
	elseif not target:IsDescendantOf(Workspace) then
		return nil
	elseif target:IsA("Model") then
		local root = target:FindFirstChild("HumanoidRootPart") or target.PrimaryPart
		return if root then root.CFrame else target:GetPivot()
	end
	return target.CFrame
end

local function bodyFrame(target, layer, root: CFrame): CFrame
	if not layer.attach then
		return root
	end
	if typeof(target) == "Instance" then
		for i, name in BODY[layer.attach] do
			local part = target:FindFirstChild(name)
			if part then
				local low = i == 2 and layer.attach ~= "torso"
				return if low then part.CFrame * CFrame.new(0, -part.Size.Y / 2, 0) else part.CFrame
			end
		end
	end
	return root * CFrame.new(layer.attach_offset[1], layer.attach_offset[2], layer.attach_offset[3])
end

function Runtime:_place(rig, target, root: CFrame, first: boolean)
	rig.root.CFrame = root
	for _, slot in rig.slots do
		if first or slot.layer.follow ~= false then
			slot.origin = bodyFrame(target, slot.layer, root)
		end
	end
end

-- `speed` is nil on the very first update. `dim` fades everything, and `ending` stops new particles.
function Runtime:_update(rig, time: number, speed: number?, dim: number, ending: boolean)
	local data = self.data
	for _, slot in rig.slots do
		local layer = slot.layer
		local kind = layer.kind
		if slot.emitters then
			-- An emitter that entered the world in this very frame may drop its particles, so the first
			-- update passes no speed and leaves them to the next frame.
			if speed then
				updateEmitters(data, slot, time, speed, dim, ending)
			end
			continue
		elseif kind == "particles" then
			updateParticles(data, rig, slot, time, dim)
			continue
		end
		local age, round = phase(data, time - layer.start)
		if kind == "mesh" then
			updateMesh(rig, slot, data.meshes[layer.mesh], age / layer.life, dim)
		elseif kind == "take" then
			updateTake(rig, slot, age / layer.life, dim)
		elseif kind == "light" then
			updateLight(slot, age / layer.life, dim)
		elseif kind == "beam" then
			updateBeam(slot, age / layer.life, dim)
		elseif kind == "trail" then
			updateTrail(slot, age / layer.life, round, dim, time == math.huge)
		elseif kind == "sound" then
			updateSound(slot, age, round, speed)
		elseif kind == "shake" then
			self:_updateShake(slot, age / layer.life, time, dim)
		elseif kind == "camera" then
			self:_updateCamera(rig, slot, age / layer.life, dim)
		elseif kind == "world" then
			self:_updateWorld(slot, age / layer.life, dim)
		end
	end
	self:_film(rig)
	local camera = Workspace.CurrentCamera
	for _, slot in rig.slots do
		if slot.seen and camera then
			lookThrough(slot, camera.CFrame.Position)
		end
	end
end

-- Build the first rig ahead of time. Yields.
function Runtime:preload()
	if #self.idle == 0 then
		local rig = self:_makeRig()
		if self.data.white or self.data.soundtrack then
			-- Fetch uploaded assets now, so that the first playback does not pop in. A failure is not worth
			-- stopping for. Hidden parts have no parent, so list them too.
			local list = { rig.folder }
			for _, slot in rig.slots do
				table.insert(list, slot.part)
				for _, item in slot.items or {} do
					table.insert(list, item.part)
				end
			end
			pcall(function()
				ContentProvider:PreloadAsync(list)
			end)
		end
		table.insert(self.idle, rig)
	end
end

-- Play at a CFrame, where -Z is forward and the origin is the character's root, or on a character, model or part
-- that the effect then follows. Returns { stop, setSpeed }. A looping effect plays until stop is called;
-- stop(seconds) fades it out. `camera = false` leaves the camera alone. `time` starts partway through and `pause` holds the effect at a moment.
-- `stepped` is called with the time after every frame, when the camera has its final place.
-- ParticleEmitters cannot start partway through, so use `pause` to look at one moment of a published effect.
function Runtime:play(target: CFrame | Instance, options: { speed: number?, time: number?, pause: number?, targets: { BasePart }?, camera: boolean?, stepped: ((number) -> ())? }?)
	assert(RunService:IsClient(), "Snowflake effects play on the client; call this from a LocalScript")
	local start = targetFrame(target)
	assert(start, "Snowflake cannot play on something that is not in the Workspace")
	local rig = table.remove(self.idle) or self:_makeRig()
	local speed = if options and options.speed then options.speed else 1
	local time = if options and options.time then options.time else 0
	local pause = options and options.pause
	local dim, fade = 1, nil
	-- Not for a player who only watches somebody else.
	local wearer = if typeof(target) == "Instance" then Players:GetPlayerFromCharacter(target) else nil
	rig.targets = if options then options.targets else nil
	rig.cinematic = not (options and options.camera == false) and (wearer == nil or wearer == Players.LocalPlayer)
	local handle = {}
	local connection
	local shown = nil

	function handle.stop(seconds: number?)
		if not connection then
			return
		elseif seconds and seconds > 0 then
			fade = seconds
			return
		end
		connection:Disconnect()
		connection = nil
		self.active[handle] = nil
		rig.targets = nil
		self:_update(rig, math.huge, 0, 0, true) -- hides everything
		if rig.track then
			rig.track:Stop()
			rig.sounding, rig.held = false, false
		end
		rig.folder.Parent = nil
		table.insert(self.idle, rig)
	end

	function handle.setSpeed(value: number)
		speed = value
	end

	self:_place(rig, target, start, true)
	rig.folder.Parent = Workspace
	self:_update(rig, story(self.data, time), nil, dim, false)
	connection = RunService.RenderStepped:Connect(function(dt)
		time += dt * speed
		if pause and time >= pause then
			time, speed = pause, 0
		end
		if fade then
			dim -= dt / fade
		end
		local at = targetFrame(target)
		if not at or dim <= 0 or (time >= self.duration and not self.data.loop) then
			handle.stop()
		else
			self:_place(rig, target, at, false)
			local now = story(self.data, time)
			self:_update(rig, now, if now == shown then 0 else speed, dim, fade ~= nil)
			updateTrack(rig, time, speed, dim)
			shown = now
			if options and options.stepped then
				options.stepped(time)
			end
		end
	end)
	self.active[handle] = true
	return handle
end

function Runtime:stopAll()
	for handle in table.clone(self.active) do
		handle.stop()
	end
end

-- Free everything the effect made. It cannot play again afterwards.
function Runtime:destroy()
	self:stopAll()
	for _, rig in self.idle do
		for _, slot in rig.slots do
			-- Hidden parts have no parent, so the folder does not take them along.
			if slot.part then
				slot.part:Destroy()
			end
			for _, item in slot.items or {} do
				if item.part then
					item.part:Destroy()
				end
			end
		end
		rig.folder:Destroy()
	end
	table.clear(self.idle)
	for _, editable in self.editables do
		editable:Destroy()
	end
	table.clear(self.editables)
end

return Runtime
