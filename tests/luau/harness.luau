-- Runs the real generated modules under Lune with small stand-ins for the Roblox services, then prints
-- what is visible at several times as JSON. test_runtime.py compares that with the Python renderer.
local fs = require("@lune/fs")
local luau = require("@lune/luau")
local process = require("@lune/process")
local roblox = require("@lune/roblox")
local serde = require("@lune/serde")

local Vector3, Vector2, CFrame = roblox.Vector3, roblox.Vector2, roblox.CFrame
local request = serde.decode("json", fs.readFile(process.args[1]))
local model = roblox.deserializeModel(fs.readFile(request.model))[1]

local guis = {} -- every BillboardGui, in creation order
local emitted, scales = {}, {} -- what ParticleEmitters were told to do
local clock = 0
local surfaces, normals = 0, 0
local ribbons, played = {}, {}
local sounds, tracks = {}, {}

local function instance(class: string)
	local children, props = {}, { ClassName = class }
	local object = setmetatable({}, {
		__index = function(_, key)
			return props[key]
		end,
		__newindex = function(self, key, value)
			if key == "Parent" then
				if props.Parent then
					props.Parent._children[self] = nil
				end
				if value then
					if class == "ImageLabel" then
						value.label = self
					end
					value._children[self] = true
				end
			end
			props[key] = value
		end,
	})
	props._children = children
	if class == "BillboardGui" then
		table.insert(guis, object)
	end
	if class == "ParticleEmitter" then
		props.Emit = function(self, count)
			local anchor = self.Parent
			local at = anchor.WorldCFrame
			assert(self.Texture and self.Size and self.Transparency and self.Lifetime, "emitter is not set up")
			table.insert(emitted, {
				name = anchor.Name,
				time = clock,
				count = count,
				position = { at.X, at.Y, at.Z },
				up = { at.UpVector.X, at.UpVector.Y, at.UpVector.Z },
				drag = self.Drag,
				speed = { self.Speed.Min, self.Speed.Max },
				life = { self.Lifetime.Min, self.Lifetime.Max },
			})
			scales[self.TimeScale] = true
		end
		props.Clear = function() end
	end
	if class == "Atmosphere" then
		props.Color, props.Decay = roblox.Color3.new(0.8, 0.8, 0.8), roblox.Color3.new(0.4, 0.4, 0.4)
	elseif class == "Beam" or class == "Trail" then
		table.insert(ribbons, object)
		props.Clear = function() end
	elseif class == "Sound" then
		props.TimeLength, props.TimePosition = request.trackSeconds or 0, 0
		table.insert(sounds, object)
		props.Stop = function()
			props.running = false
		end
		props.Pause = props.Stop
		props.Resume = function()
			props.running = true
		end
		props.Play = function(self)
			props.running, props.TimePosition = true, 0
			table.insert(played, { id = self.SoundId, time = clock, pitch = self.PlaybackSpeed })
		end
	elseif class == "Model" then
		props.IsA = function(_, name)
			return name == "Model"
		end
		props.IsDescendantOf = function(self)
			return self.Parent ~= nil
		end
		props.FindFirstChild = function(self, name)
			for child in self._children do
				if child.Name == name then
					return child
				end
			end
			return nil
		end
	end
	props.Destroy = function(self)
		assert(not props.destroyed, "destroyed twice")
		self.Parent = nil
		props.destroyed = true
	end
	props.Clone = function()
		local copy = instance(class)
		for key, value in props do
			if type(value) ~= "function" and key ~= "Parent" and key ~= "_children" then
				copy[key] = value
			end
		end
		return copy
	end
	return object
end

-- Editable memory, as measured in a Studio playtest: 80 MiB, of which a resizable mesh reserves about 10.
local MIB = 1024 * 1024
local budget = (request.budgetMiB or 80) * MIB
local peak, used = 0, 0
local function reserve(bytes)
	if used + bytes > budget then
		return false
	end
	used += bytes
	peak = math.max(peak, used)
	return true
end

-- An uploaded mesh has the same geometry as the one it was made from.
local function solid(content)
	if not content.uri then
		return content
	end
	local info = assert(request.uploads[content.uri], "unknown mesh asset")
	local vertices, uvs = {}, {}
	for i = 1, #info.uvs do
		vertices[i] = Vector3.new(unpack(info.vertices[i]))
		uvs[i] = Vector2.new(unpack(info.uvs[i]))
	end
	return { opaque = { vertices = vertices, uvs = uvs, faces = {} } }
end

local stepped = {}
local images = 0
local AssetService = {}
function AssetService:CreateEditableImage(options)
	if not reserve(options.Size.X * options.Size.Y * 4) then
		return nil
	end
	images += 1
	return {
		size = options.Size,
		WritePixelsBuffer = function(image, position, size, pixels)
			assert(position == Vector2.zero and size == options.Size, "wrong region")
			assert(buffer.len(pixels) == size.X * size.Y * 4, "wrong pixel count")
			image.pixels = pixels
		end,
		Destroy = function()
			used -= options.Size.X * options.Size.Y * 4
		end,
	}
end
function AssetService:CreateEditableMesh()
	if not reserve(10 * MIB) then
		return nil
	end
	local mesh = { vertices = {}, normals = {}, uvs = {}, faces = {} }
	local function adder(list)
		return function(_, value)
			assert(value ~= nil)
			table.insert(list, value)
			return #list
		end
	end
	mesh.AddVertex, mesh.AddNormal, mesh.AddUV = adder(mesh.vertices), adder(mesh.normals), adder(mesh.uvs)
	function mesh:AddTriangle(a, b, c)
		assert(self.vertices[a] and self.vertices[b] and self.vertices[c], "bad vertex id")
		table.insert(self.faces, { a, b, c })
		return #self.faces
	end
	function mesh:SetFaceUVs(face, ids)
		assert(self.faces[face] and #ids == 3 and self.uvs[ids[1]] and self.uvs[ids[2]] and self.uvs[ids[3]])
	end
	function mesh:SetFaceNormals(face, ids)
		assert(self.faces[face] and #ids == 3 and self.normals[ids[1]])
	end
	function mesh:SetUV(id, value)
		assert(self.uvs[id], "bad uv id")
		self.uvs[id] = value
	end
	function mesh:Destroy()
		assert(not self.destroyed)
		self.destroyed = true
		used -= 10 * MIB
	end
	return mesh
end
function AssetService:CreateDataModelContentAsync(content)
	local source = content.object
	if source.pixels then
		return "Success", { opaque = { pixels = source.pixels } }
	end
	assert(#source.faces > 0 and not source.destroyed, "nothing to store")
	return "Success", { opaque = { vertices = source.vertices, uvs = source.uvs, faces = source.faces } }
end
function AssetService:CreateEditableMeshAsync(content, options)
	assert(options.FixedSize and (content.opaque or content.uri), "expected a fixed-size copy of static content")
	if request.noEditing then
		error("EditableMesh is not accessible.")
	end
	content = solid(content)
	if not reserve(MIB) then
		return nil
	end
	-- Ids differ from the original mesh on purpose.
	local copy = { vertices = content.opaque.vertices, uvs = table.clone(content.opaque.uvs) }
	function copy:GetFaces()
		local ids = {}
		for i in content.opaque.faces do
			table.insert(ids, i)
		end
		return ids
	end
	function copy:GetFaceVertices(face)
		return content.opaque.faces[face]
	end
	function copy:GetFaceUVs(face)
		local ids = {}
		for i, vertex in content.opaque.faces[face] do
			ids[i] = vertex + 1000
		end
		return ids
	end
	function copy:GetPosition(vertex)
		return self.vertices[vertex]
	end
	function copy:Destroy()
		used -= MIB
	end
	function copy:GetUVs()
		local ids = {}
		for i = #self.uvs, 1, -1 do
			table.insert(ids, i + 1000)
		end
		return ids
	end
	function copy:GetUV(id)
		return self.uvs[id - 1000]
	end
	function copy:SetUV(id, value)
		assert(self.uvs[id - 1000], "bad uv id")
		self.uvs[id - 1000] = value
	end
	return copy
end
function AssetService:CreateMeshPartAsync(content)
	local part = instance("MeshPart")
	content = solid(content)
	local low, high = Vector3.one * math.huge, Vector3.one * -math.huge
	local source = content.opaque or content.object
	assert(not source.destroyed, "mesh was destroyed")
	for _, v in source.vertices do
		low, high = low:Min(v), high:Max(v)
	end
	assert(((low + high) / 2).Magnitude < 1e-3, "mesh is not centered")
	part.mesh = source
	part.Size = (high - low):Max(Vector3.one * 0.001)
	part.fullSize = part.Size
	return part
end
function AssetService:CreateSurfaceAppearanceAsync(maps)
	if maps.NormalMap then
		normals += 1
	end
	for _, map in { maps.ColorMap, maps.EmissiveMask, maps.NormalMap, maps.RoughnessMap, maps.MetalnessMap } do
		-- Studio 0.751 refuses uploaded images here.
		local source = map.object or map.opaque
		assert(source and source.pixels, "value should be Content of an EditableImage, or made from one")
	end
	return instance("SurfaceAppearance")
end

local decoded = {}
local services = {
	AssetService = AssetService,
	EncodingService = {},
	HttpService = {
		JSONDecode = function(_, text)
			return serde.decode("json", text)
		end,
	},
	GuiService = {},
	ContentProvider = { PreloadAsync = function() end },
	RunService = {
		IsClient = function()
			return true
		end,
		RenderStepped = {
			Connect = function(_, fn)
				stepped[fn] = true
				return {
					Disconnect = function()
						stepped[fn] = nil
					end,
				}
			end,
		},
	},
	Workspace = instance("Workspace"),
	Players = {
		GetPlayerFromCharacter = function()
			return nil
		end,
	},
	Lighting = instance("Lighting"),
}
local light = services.Lighting
light.Ambient, light.OutdoorAmbient = roblox.Color3.fromRGB(70, 70, 70), roblox.Color3.fromRGB(120, 120, 120)
light.Brightness, light.EnvironmentDiffuseScale, light.EnvironmentSpecularScale = 3, 1, 1
light.FindFirstChildOfClass = function(self, class)
	for child in self._children do
		if child.ClassName == class then
			return child
		end
	end
	return nil
end
if request.camera then
	local camera = instance("Camera")
	camera.CFrame, camera.FieldOfView, camera.CameraType = CFrame.new(0, 5, 20), 70, "Custom"
	services.Workspace.CurrentCamera = camera
end

-- Base64 decoding, since Lune has none built in.
local alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
local lookup = {}
for i = 1, 64 do
	lookup[string.byte(alphabet, i)] = i - 1
end
function services.EncodingService:Base64Decode(data)
	local n = buffer.len(data)
	local pad = 0
	while pad < 2 and buffer.readu8(data, n - 1 - pad) == 61 do
		pad += 1
	end
	local out = buffer.create(n // 4 * 3 - pad)
	local at = 0
	for i = 0, n - 1, 4 do
		local word = 0
		for k = 0, 3 do
			word = word * 64 + (lookup[buffer.readu8(data, i + k)] or 0)
		end
		for k = 2, 0, -1 do
			if at < buffer.len(out) then
				buffer.writeu8(out, at, bit32.extract(word, k * 8, 8))
				at += 1
			end
		end
	end
	return out
end
function services.EncodingService:DecompressBuffer(data)
	local pixels = serde.decompress("zstd", data)
	table.insert(decoded, serde.hash("sha256", pixels))
	return buffer.fromstring(pixels) -- Lune returns a string here; Roblox returns a buffer
end

local environment = {
	game = {
		GetService = function(_, name)
			return assert(services[name], name)
		end,
	},
	Instance = { new = instance },
	Content = {
		fromObject = function(object)
			assert(object, "empty content")
			return { object = object }
		end,
		fromUri = function(uri)
			return { uri = uri }
		end,
	},
	typeof = function(value)
		return if type(value) == "table" and value._children then "Instance" else typeof(value)
	end,
	Vector3 = Vector3,
	Vector2 = Vector2,
	CFrame = CFrame,
	UDim2 = roblox.UDim2,
	Color3 = roblox.Color3,
	ColorSequence = roblox.ColorSequence,
	NumberRange = roblox.NumberRange,
	NumberSequence = roblox.NumberSequence,
	NumberSequenceKeypoint = roblox.NumberSequenceKeypoint,
	Enum = setmetatable({}, {
		__index = function()
			return setmetatable({}, {
				__index = function(_, key)
					return key
				end,
			})
		end,
	}),
}

local function load(module)
	local env = table.clone(environment)
	env.script = {
		WaitForChild = function(_, name)
			local child = assert(module:FindFirstChild(name), name)
			if child.ClassName ~= "SurfaceAppearance" then
				return child
			end
			assert(child.ColorMapContent.Uri and child.EmissiveMaskContent.Uri, "surface has no images")
			return {
				Clone = function()
					surfaces += 1
					return instance("SurfaceAppearance")
				end,
			}
		end,
	}
	env.require = load
	return luau.load(module.Source, { debugName = module.Name, environment = env })()
end

local function xyz(v)
	return { v.X, v.Y, v.Z }
end

local effect = load(model)
if request.data then
	-- The way a live update arrives: data as JSON, next to the same texture chunks.
	local container = {
		WaitForChild = function(_, name)
			return assert(model:FindFirstChild(name), name)
		end,
	}
	effect = load(model:FindFirstChild("Runtime")).new(container, serde.decode("json", request.data))
end
effect:preload()
local origin = CFrame.new(unpack(request.origin)) * CFrame.Angles(0, request.yaw, 0)
local target, root = origin, nil
if request.walk then
	-- A character that moves `walk` studs per second along X.
	target = instance("Model")
	target.Parent = services.Workspace
	for name, at in request.body do
		local part = instance("Part")
		part.Name = name
		part.Size = Vector3.one * 2
		part.offset = CFrame.new(unpack(at))
		part.CFrame = origin * part.offset
		part.Parent = target
		if name == "HumanoidRootPart" then
			root = part
		end
	end
end
local handle = effect:play(target)
local frames, now = {}, 0
for _, time in request.times do
	clock = time
	if root then
		for part in target._children do
			part.CFrame = CFrame.new(time * request.walk, 0, 0) * origin * part.offset
		end
	end
	for step in stepped do
		step(time - now)
	end
	for _, sound in sounds do
		if sound.running and sound.TimeLength > 0 then
			table.insert(tracks, { time = time, at = sound.TimePosition, speed = sound.PlaybackSpeed, volume = sound.Volume })
			sound.TimePosition += (request.times[#frames + 2] or time) - time
		end
	end
	now = time
	local frame = { meshes = {}, boards = {}, ribbons = {}, light = light.Brightness }
	local camera = services.Workspace.CurrentCamera
	if camera then
		local look = camera.CFrame.LookVector
		frame.camera = {
			at = { camera.CFrame.X, camera.CFrame.Y, camera.CFrame.Z },
			look = { look.X, look.Y, look.Z },
			view = camera.FieldOfView,
			kind = camera.CameraType,
		}
	end
	local folder
	for child in services.Workspace._children do
		folder = if child.ClassName == "Folder" then child else folder
	end
	for _, ribbon in ribbons do
		if ribbon.Enabled then
			local function at(anchor)
				return xyz(if anchor.WorldPosition then anchor.WorldPosition else anchor.WorldCFrame.Position)
			end
			table.insert(frame.ribbons, {
				name = ribbon.Attachment0.Name,
				ends = { at(ribbon.Attachment0), at(ribbon.Attachment1) },
				arm = if ribbon.CurveSize0 then xyz(ribbon.Attachment0.WorldCFrame.RightVector * ribbon.CurveSize0) else nil,
				width = ribbon.Width0,
				hidden = ribbon.LocalTransparencyModifier,
			})
		end
	end
	for child in if folder then folder._children else {} do
		if child.ClassName == "MeshPart" then
			local mesh, points = child.mesh, {}
			for _, i in { 1, #mesh.vertices // 2 + 1, #mesh.vertices } do
				local local_ = mesh.vertices[i] * (child.Size / child.fullSize)
				table.insert(points, xyz(child.CFrame * local_))
				table.insert(points, { mesh.uvs[i].X, mesh.uvs[i].Y, 0 })
			end
			table.insert(frame.meshes, { name = child.Name, points = points, transparency = child.Transparency })
		end
	end
	for _, gui in guis do
		if gui.Enabled then
			local anchor, label = gui.Parent, gui.label
			local offset = label.ImageRectOffset or Vector2.zero
			table.insert(frame.boards, {
				name = anchor.Name,
				position = xyz(anchor.WorldPosition),
				size = { gui.Size.X.Scale, gui.Size.Y.Scale },
				rect = { offset.X, offset.Y },
				rotation = label.Rotation,
				transparency = label.ImageTransparency,
			})
		end
	end
	frames[#frames + 1] = frame
end
if request.vanish then
	target.Parent = nil -- the character is gone, so the effect has to stop by itself
	for step in stepped do
		step(0.01)
	end
elseif effect.data.loop then
	handle.stop(0.5)
	local fading = next(stepped) ~= nil
	for _ = 1, 3 do
		for step in stepped do
			step(0.2)
		end
	end
	assert(fading and not next(stepped), "a loop fades out and then stops")
end
for step in stepped do
	step(1000)
end
if root then
	target.Parent = nil
end
local again = effect:play(origin) -- must reuse the finished rig
local imagesAfterReuse = images
again.stop()
handle.stop()
local held = effect:play(origin, { pause = 0.5 })
for _ = 1, 3 do
	for step in stepped do
		step(1000)
	end
end
local paused = next(stepped) ~= nil
held.stop()
if request.interrupt then
	-- Played again while it still runs, and both stopped halfway.
	local first = effect:play(origin)
	for step in stepped do
		step(request.interrupt)
	end
	local second = effect:play(origin)
	for step in stepped do
		step(0.1)
	end
	local folders = 0
	for child in services.Workspace._children do
		folders += if child.ClassName == "Folder" then 1 else 0
	end
	assert(folders == 2, "two playbacks do not share their parts")
	first.stop()
	second.stop()
	assert(not next(stepped), "a stopped effect still runs")
	for child in services.Workspace._children do
		assert(child.ClassName ~= "Folder", "a stopped effect left something behind")
	end
end
local idle = #effect.idle
effect:destroy()
print(serde.encode("json", {
	unfreed = used,
	surfaces = surfaces,
	paused = paused,
	played = played,
	tracks = tracks,
	restored = { light = light.Brightness, air = next(light._children) ~= nil },
	maps = normals,
	emitted = emitted,
	frames = frames,
	images = imagesAfterReuse,
	hashes = decoded,
	leftovers = if next(services.Workspace._children) or next(stepped) then 1 else 0,
	idle = idle,
	peakMiB = peak / MIB,
}))
