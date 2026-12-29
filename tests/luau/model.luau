-- Runs the generated model module (Model.luau with its data) with small stand-ins for the Roblox services, strict about
-- what Studio is strict about, and prints what it built as JSON.
local fs = require("@lune/fs")
local luau = require("@lune/luau")
local process = require("@lune/process")
local roblox = require("@lune/roblox")
local serde = require("@lune/serde")

local Vector3, Vector2, CFrame = roblox.Vector3, roblox.Vector2, roblox.CFrame
local file, budget = process.args[1], tonumber(process.args[2]) * 1024 * 1024
local module = roblox.deserializeModel(fs.readFile(file))[1]
local used, peak, images, meshes = 0, 0, 0, 0

local function reserve(bytes)
	if used + bytes > budget then
		return false
	end
	used += bytes
	peak = math.max(peak, used)
	return true
end

local function instance(class)
	local self = { ClassName = class, children = {} }
	local proxy = {}
	function self.Clone()
		local copy = instance(class)
		for k, v in self do
			if type(v) ~= "function" and k ~= "children" and k ~= "Parent" then
				copy[k] = v
			end
		end
		for _, child in self.children do
			local c = child:Clone()
			c.Parent = copy
		end
		return copy
	end
	return setmetatable(proxy, {
		__index = self,
		__newindex = function(_, k, v)
			if k == "Parent" and v then
				table.insert(v.children, proxy)
			end
			self[k] = v
		end,
	})
end

local AssetService = {}
function AssetService:CreateEditableImage(options)
	local bytes = options.Size.X * options.Size.Y * 4
	if not reserve(bytes) then
		return nil
	end
	images += 1
	local image = { bytes = bytes }
	function image:WritePixelsBuffer(at, size, pixels)
		assert(at == Vector2.zero and size == options.Size and buffer.len(pixels) == bytes, "wrong pixels")
		self.filled = true
	end
	function image:Destroy()
		used -= bytes
	end
	return image
end
function AssetService:CreateEditableMesh()
	if not reserve(10 * 1024 * 1024) then
		return nil
	end
	meshes += 1
	local mesh = { v = {}, n = {}, uv = {}, faces = {}, bones = {}, names = {}, own = {}, weights = {} }
	local function adder(list, kind)
		return function(_, value)
			assert(typeof(value) == kind, "expected " .. kind)
			table.insert(list, value)
			return #list
		end
	end
	mesh.AddVertex, mesh.AddNormal, mesh.AddUV = adder(mesh.v, "Vector3"), adder(mesh.n, "Vector3"), adder(mesh.uv, "Vector2")
	function mesh:AddTriangle(a, b, c)
		assert(self.v[a] and self.v[b] and self.v[c] and a ~= b and b ~= c and a ~= c, "bad triangle")
		table.insert(self.faces, { a, b, c })
		return #self.faces
	end
	function mesh:SetFaceNormals(face, ids)
		assert(self.faces[face] and self.n[ids[1]] and self.n[ids[2]] and self.n[ids[3]])
	end
	function mesh:SetFaceUVs(face, ids)
		assert(self.faces[face] and self.uv[ids[1]] and self.uv[ids[2]] and self.uv[ids[3]])
	end
	function mesh:AddBone(options)
		-- Studio refuses a bone without Virtual, and a virtual bone only moves with a face.
		assert(options.Virtual == false, "Missing bone Virtual value")
		assert(typeof(options.CFrame) == "CFrame" and not self.names[options.Name], "bad bone")
		assert(options.ParentId == nil or self.bones[options.ParentId], "bad parent")
		self.names[options.Name] = true
		table.insert(self.bones, options)
		return #self.bones
	end
	function mesh:SetVertexBones(id, ids)
		assert(self.v[id] and #ids <= 4 and #ids > 0)
		for _, bone in ids do
			assert(self.bones[bone], "bad bone id")
		end
		self.own[id] = #ids
	end
	function mesh:SetVertexBoneWeights(id, weights)
		assert(self.own[id] == #weights, "set the bones first")
		self.weights[id] = true
	end
	function mesh:Destroy()
		used -= 10 * 1024 * 1024
	end
	return mesh
end
function AssetService:CreateDataModelContentAsync(content)
	local source = content.object
	assert(source.filled or #source.faces > 0, "nothing to store")
	assert(not source.bones or #source.bones == 0 or #source.weights == #source.v, "points without a bone")
	return "Success", { fixed = source }
end
function AssetService:CreateMeshPartAsync(content, options)
	assert(content.fixed and options.CollisionFidelity, "expected fixed content")
	local low, high = Vector3.one * math.huge, Vector3.one * -math.huge
	for _, v in content.fixed.v do
		low, high = low:Min(v), high:Max(v)
	end
	assert(((low + high) / 2).Magnitude < 1e-3, "mesh is not centered")
	local part = instance("MeshPart")
	part.Size, part.mesh = high - low, content.fixed
	return part
end

local lookup = {}
for i, c in string.split("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/", "") do
	lookup[string.byte(c)] = i - 1
end
local EncodingService = {}
function EncodingService:Base64Decode(data)
	local text = buffer.tostring(data)
	local pad = if text:sub(-2) == "==" then 2 elseif text:sub(-1) == "=" then 1 else 0
	local out, at = buffer.create(#text // 4 * 3 - pad), 0
	for i = 1, #text, 4 do
		local word = 0
		for k = 0, 3 do
			word = word * 64 + (lookup[text:byte(i + k)] or 0)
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
function EncodingService:DecompressBuffer(data)
	return buffer.fromstring(serde.decompress("zstd", data))
end

local services = {
	AssetService = AssetService,
	EncodingService = EncodingService,
	HttpService = {
		JSONDecode = function(_, text)
			return serde.decode("json", text)
		end,
	},
}
local names = setmetatable({}, { __index = function(_, key) return key end })
local environment = {
	game = { GetService = function(_, name) return assert(services[name], name) end },
	script = module,
	require = function(child)
		return luau.load(child.Source, { debugName = child.Name })()
	end,
	Instance = { new = instance },
	Content = { fromObject = function(object) return { object = object } end },
	Vector3 = Vector3, Vector2 = Vector2, CFrame = CFrame,
	Enum = setmetatable({}, { __index = function() return names end }),
}
local maker = luau.load(module.Source, { debugName = module.Name, environment = environment })()

local function describe(model)
	local parts = {}
	for _, part in model.children do
		local bones = {}
		local function walk(at, parent)
			for _, bone in at.children do
				table.insert(bones, { name = bone.Name, parent = parent, at = { bone.CFrame.X, bone.CFrame.Y, bone.CFrame.Z } })
				walk(bone, bone.Name)
			end
		end
		walk(part, "")
		table.insert(parts, {
			name = part.Name, triangles = #part.mesh.faces, points = #part.mesh.v, bones = bones,
			size = { part.Size.X, part.Size.Y, part.Size.Z }, at = { part.CFrame.X, part.CFrame.Y, part.CFrame.Z },
			textured = part.TextureContent.fixed ~= nil,
		})
	end
	return parts
end

local out = { versions = {} }
for version = 1, 3 do
	local model, why = maker.build(version)
	if not model then
		out.why = why
		break
	end
	table.insert(out.versions, describe(model))
end
if not out.why then
	local before = meshes
	maker.build(1)
	maker.build()
	out.again = meshes - before
end
out.images, out.left, out.peakMiB = images, used, peak / 1024 / 1024
print(serde.encode("json", out))
