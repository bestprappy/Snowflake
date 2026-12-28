--!nonstrict
-- Snowflake runtime: plays compiled effect data on the client.
-- Textures and meshes travel inside the module, so nothing has to be uploaded to try an effect.
local AssetService = game:GetService("AssetService")
local EncodingService = game:GetService("EncodingService")
local RunService = game:GetService("RunService")
local Workspace = game:GetService("Workspace")

local ITEM_FIELDS = 14
-- Roblox only blends soft alpha edges on a mesh when the part itself is slightly transparent.
local MIN_TRANSPARENCY = 0.02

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

local function loadImage(container: Instance, id: string, info)
	local parts = table.create(info.chunks)
	for i = 1, info.chunks do
		parts[i] = require(container:WaitForChild(`Texture_{id}_{i}`) :: ModuleScript)
	end
	local packed = EncodingService:Base64Decode(buffer.fromstring(table.concat(parts)))
	local pixels = EncodingService:DecompressBuffer(packed, Enum.CompressionAlgorithm.Zstd)
	local size = Vector2.new(info.width, info.height)
	local image = need(AssetService:CreateEditableImage({ Size = size }), "an image")
	image:WritePixelsBuffer(Vector2.zero, size, pixels)
	return image
end

local function whiteImage()
	local size = Vector2.new(4, 4)
	local pixels = buffer.create(64)
	buffer.fill(pixels, 0, 255)
	local image = need(AssetService:CreateEditableImage({ Size = size }), "an image")
	image:WritePixelsBuffer(Vector2.zero, size, pixels)
	return image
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
-- Returns nil when the device has no memory left; the arc then fades in and out without its sweep.
local function editableCopy(content)
	local ok, editable = pcall(function()
		return AssetService:CreateEditableMeshAsync(content, { FixedSize = true })
	end)
	if not ok or not editable then
		return nil, nil
	end
	-- The copy has its own ids, so read the coordinates back instead of assuming an order.
	local uvs = {}
	for _, id in editable:GetUVs() do
		table.insert(uvs, { id = id, value = editable:GetUV(id) })
	end
	return editable, uvs
end

function Runtime.new(container: Instance, data)
	return setmetatable({
		data = data,
		container = container,
		duration = data.duration,
		images = nil,
		meshes = {},
		idle = {},
		active = {},
	}, Runtime)
end

function Runtime:_load()
	if self.images then
		return
	end
	-- Meshes first: each needs a lot of editable memory for a moment, before the textures move in for good.
	for id, info in self.data.meshes do
		self.meshes[id] = step(`building mesh '{id}'`, bakeMesh, info)
	end
	local images = {}
	for id, info in self.data.textures do
		images[id] = step(`loading texture '{id}'`, loadImage, self.container, id, info)
	end
	self.white = whiteImage()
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
	local surface = step(`creating the surface of '{layer.name}'`, function()
		return AssetService:CreateSurfaceAppearanceAsync({
			ColorMap = Content.fromObject(self.images[layer.texture]),
			EmissiveMask = Content.fromObject(self.white),
		})
	end)
	surface.AlphaMode = Enum.AlphaMode.Transparency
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
	gui.Brightness = math.max(1, layer.brightness)
	gui.ClipsDescendants = false
	gui.Enabled = false
	local label = Instance.new("ImageLabel")
	label.BackgroundTransparency = 1
	label.AnchorPoint = Vector2.new(0.5, 0.5)
	label.Position = UDim2.fromScale(0.5, 0.5)
	label.Size = UDim2.fromScale(1, 1)
	label.ImageColor3 = Color3.fromRGB(layer.color[1], layer.color[2], layer.color[3])
	label.ImageContent = Content.fromObject(self.images[layer.texture])
	if info.frames > 1 then
		label.ImageRectSize = Vector2.new(info.width / info.cols, info.height / info.rows)
	end
	label.Parent = gui
	gui.Parent = anchor
	return { anchor = anchor, gui = gui, label = label, info = info }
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
			if layer.sweep then
				-- A sweep edits texture coordinates, so it cannot share its mesh with other playbacks.
				slot.editable, slot.uvs = editableCopy(content)
				if slot.editable then
					content = Content.fromObject(slot.editable)
				end
			end
			slot.part = self:_makePart(layer, content)
			slot.size = slot.part.Size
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
		end
		slots[index] = slot
	end
	return { folder = folder, root = root, slots = slots }
end

-- Playback -----------------------------------------------------------------------------------------

local function setTransparency(part, opacity: number)
	part.Transparency = math.max(MIN_TRANSPARENCY, 1 - opacity)
end

local function updateMesh(rig, slot, info, origin: CFrame, time: number)
	local layer = slot.layer
	local t = (time - layer.start) / layer.life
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
	slot.part.Size = slot.size * scale:Max(Vector3.one * 0.001)
	slot.part.CFrame = origin
		* CFrame.new(layer.position[1], layer.position[2], layer.position[3])
		* CFrame.Angles(layer.rotation[1], layer.rotation[2], layer.rotation[3])
		* CFrame.Angles(0, sampleTrack(layer.spin, t, 1, 0), 0)
		* CFrame.new(center * scale)
	setTransparency(slot.part, sampleTrack(layer.opacity, t, 1, 0))
	if slot.editable then
		local shift = 1 - 2 * sampleTrack(layer.sweep, t, 1, 0)
		for _, uv in slot.uvs do
			-- Clamping parks the hidden part of the arc on the texture's transparent first and last columns.
			slot.editable:SetUV(uv.id, Vector2.new(math.clamp(uv.value.X + shift, 0, 1), uv.value.Y))
		end
	end
	slot.part.Parent = rig.folder
end

local function updateParticles(rig, slot, origin: CFrame, time: number)
	local layer = slot.layer
	local frame = origin
		* CFrame.new(layer.position[1], layer.position[2], layer.position[3])
		* CFrame.Angles(layer.rotation[1], layer.rotation[2], layer.rotation[3])
	local items = layer.items
	for i, item in slot.items do
		local base = (i - 1) * ITEM_FIELDS
		local age = time - items[base + 1]
		local t = age / items[base + 2]
		local visible = t >= 0 and t < 1
		if not visible then
			if item.part then
				item.part.Parent = nil
			else
				item.gui.Enabled = false
			end
			continue
		end
		local offset = particleOffset(layer, items, base, age)
		local size = items[base + 9]
		local angle = items[base + 13] + items[base + 14] * age
		local opacity = sampleTrack(layer.opacity, t, 1, 0)
		local sx = sampleTrack(layer.scale, t, 3, 0) * size
		local sy = sampleTrack(layer.scale, t, 3, 1) * size
		if item.part then
			local sz = sampleTrack(layer.scale, t, 3, 2) * size
			local axis = Vector3.new(items[base + 10], items[base + 11], items[base + 12])
			item.part.Size = item.size * Vector3.new(sx, sy, sz):Max(Vector3.one * 0.001)
			item.part.CFrame = frame * CFrame.new(offset) * CFrame.fromAxisAngle(axis, angle)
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

local function updateLight(slot, origin: CFrame, time: number)
	local layer = slot.layer
	local t = (time - layer.start) / layer.life
	local visible = t >= 0 and t < 1
	slot.light.Enabled = visible
	if visible then
		slot.anchor.WorldPosition = (origin * CFrame.new(layer.position[1], layer.position[2], layer.position[3])).Position
		slot.light.Brightness = layer.brightness * sampleTrack(layer.opacity, t, 1, 0)
	end
end

function Runtime:_update(rig, origin: CFrame, time: number)
	for _, slot in rig.slots do
		local kind = slot.layer.kind
		if kind == "mesh" then
			updateMesh(rig, slot, self.data.meshes[slot.layer.mesh], origin, time)
		elseif kind == "particles" then
			updateParticles(rig, slot, origin, time)
		else
			updateLight(slot, origin, time)
		end
	end
end

-- Build the first rig ahead of time. Yields.
function Runtime:preload()
	if #self.idle == 0 then
		table.insert(self.idle, self:_makeRig())
	end
end

-- Play at a CFrame: -Z is forward, and the origin is the character's root. Returns { stop, setSpeed }.
function Runtime:play(origin: CFrame, options: { speed: number?, time: number? }?)
	assert(RunService:IsClient(), "Snowflake effects play on the client; call this from a LocalScript")
	local rig = table.remove(self.idle) or self:_makeRig()
	local speed = if options and options.speed then options.speed else 1
	local time = if options and options.time then options.time else 0
	local handle = {}
	local connection

	function handle.stop()
		if not connection then
			return
		end
		connection:Disconnect()
		connection = nil
		self.active[handle] = nil
		self:_update(rig, origin, math.huge) -- hides everything
		rig.folder.Parent = nil
		table.insert(self.idle, rig)
	end

	function handle.setSpeed(value: number)
		speed = value
	end

	rig.root.CFrame = origin
	rig.folder.Parent = Workspace
	self:_update(rig, origin, time)
	connection = RunService.RenderStepped:Connect(function(dt)
		time += dt * speed
		if time >= self.duration then
			handle.stop()
		else
			self:_update(rig, origin, time)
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

return Runtime
