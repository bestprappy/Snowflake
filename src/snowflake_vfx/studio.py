"""Live preview and publishing: talks to the MCP server built into Roblox Studio.

A preview only ever touches two things in the open place: `ReplicatedStorage.Snowflake.<effect>` and the
`SnowflakePreview` LocalScript in StarterPlayerScripts. Both can be undone in Studio with Ctrl+Z.
Publishing creates assets for the owner of the open place and leaves the place itself as it was.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import queue
import re
import shlex
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from . import __version__
from .diagnostics import SnowflakeError
from .mesh import rotation
from .render import CAMERAS
from .roblox import Node

if TYPE_CHECKING:
    from typing_extensions import Self

PIECE = 100_000  # characters of source sent per call


def server_command() -> list[str] | None:
    if custom := os.environ.get("SNOWFLAKE_STUDIO_MCP"):
        return shlex.split(custom)
    if platform.system() == "Windows" and (local := os.environ.get("LOCALAPPDATA")):
        script = Path(local, "Roblox", "mcp.bat")
        return ["cmd.exe", "/c", str(script)] if script.is_file() else None
    mac = Path("/Applications/RobloxStudio.app/Contents/MacOS/StudioMCP")
    return [str(mac)] if mac.is_file() else None


def lua_string(text: str) -> str:
    """A long-bracket literal, which needs no escaping. Luau drops the first newline."""
    level = "=" * 4
    while f"]{level}]" in text or text.endswith(f"]{level}"):
        level += "="
    return f"[{level}[\n{text}]{level}]"


class StudioClient:
    """A minimal MCP client: newline-delimited JSON-RPC over stdin and stdout."""

    def __init__(self, timeout: float = 60):
        command = server_command()
        if not command:
            raise SnowflakeError.make("SF501", "Roblox Studio's MCP server was not found",
                                      hint="Install or update Roblox Studio, then open it once")
        self.timeout = timeout
        self.studio_id = ""
        self._id = 0
        self._lines: queue.Queue[str | None] = queue.Queue()
        try:
            self._process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        except OSError as err:
            raise SnowflakeError.make("SF501", f"Could not start Studio's MCP server: {err}") from None
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self._request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "snowflake", "version": __version__}})
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def close(self) -> None:
        try:
            self._process.stdin.close()  # the server exits when its input ends
            self._process.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            self._process.kill()

    def _read(self) -> None:
        for line in self._process.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _send(self, message: dict[str, Any]) -> None:
        try:
            self._process.stdin.write(json.dumps(message) + "\n")
            self._process.stdin.flush()
        except OSError:
            raise SnowflakeError.make("SF501", "Studio's MCP server closed the connection") from None

    def _request(self, method: str, params: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        self._id += 1
        self._send({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params})
        deadline = time.monotonic() + (timeout or self.timeout)
        while True:
            try:
                line = self._lines.get(timeout=max(0.01, deadline - time.monotonic()))
            except queue.Empty:
                raise SnowflakeError.make("SF501", "Studio's MCP server did not answer in time") from None
            if line is None:
                raise SnowflakeError.make("SF501", "Studio's MCP server stopped", hint="In Studio, open Assistant > "
                                          "... > Manage MCP Servers and turn on Enable Studio as MCP server")
            try:
                message = json.loads(line)
            except ValueError:
                continue  # log output
            if message.get("id") != self._id or "method" in message:
                continue
            if "error" in message:
                raise SnowflakeError.make("SF502", f"Studio refused {method}: {message['error'].get('message')}")
            return message["result"]

    def call(self, tool: str, **arguments) -> list[dict[str, Any]]:
        if self.studio_id:
            arguments["studio_id"] = self.studio_id
        result = self._request("tools/call", {"name": tool, "arguments": arguments})
        content = result.get("content", [])
        if result.get("isError"):
            raise SnowflakeError.make("SF502", f"Studio reported: {_text(content)}")
        return content

    def luau(self, code: str, model: str = "Edit") -> str:
        return _text(self.call("execute_luau", code=code, datamodel_type=model))

    def studios(self) -> list[dict[str, Any]]:
        try:
            return json.loads(_text(self.call("list_roblox_studios")))["studios"]
        except (ValueError, KeyError, TypeError):
            raise SnowflakeError.make("SF502", "Studio sent an unexpected list of open places") from None

    def mode(self) -> str:
        return next((str(s.get("mode")) for s in self.studios() if s.get("id") == self.studio_id), "Closed")

    def choose(self, wanted: str | None) -> dict[str, Any]:
        """Select the place to work in. Never guesses when several are open."""
        found = self.studios()
        if wanted:
            text = wanted.lower()
            found = [s for s in found if text in (str(s.get("id")).lower(), str(s.get("placeId")))
                     or text in str(s.get("name", "")).lower()]
        names = "; ".join(str(s.get("name")) for s in found)
        if not found:
            raise SnowflakeError.make("SF503", f"No open place matches '{wanted}'" if wanted
                                      else "No place is open in Roblox Studio")
        if len(found) > 1:
            raise SnowflakeError.make("SF503", f"Several places are open: {names}",
                                      hint="Pick one with --studio and part of its name, or its place id")
        self.studio_id = found[0]["id"]
        return found[0]


def _text(content: list[dict[str, Any]]) -> str:
    return "\n".join(c["text"] for c in content if c.get("type") == "text")


def write_source(client: StudioClient, where: str, label: str, source: str) -> None:
    """Fill an empty script in pieces, and check that all of it arrived."""
    length = "0"
    for i in range(0, len(source), PIECE):
        length = client.luau(f"-- snowflake: append\nlocal m = {where}\nm.Source ..= "
                             f"{lua_string(source[i : i + PIECE])}\nreturn #m.Source")
    if length.strip() != str(len(source.encode())):
        raise SnowflakeError.make("SF502", f"Studio stored {length} of {len(source)} characters of {label}; "
                                  "nothing was replaced")


def stage(client: StudioClient, parent: str, name: str, source: str) -> None:
    """Store a ModuleScript under a temporary object in ServerStorage."""
    where = f'game:GetService("ServerStorage").{parent}'
    client.luau(f"""-- snowflake: module
local m = Instance.new("ModuleScript")
m.Name = {json.dumps(name)}
m.Source = ""
m.Parent = {where}
return "ok\"""")
    write_source(client, f"{where}:FindFirstChild({json.dumps(name)})", name, source)
    client.luau(f"""-- snowflake: key
local m = {where}:FindFirstChild({json.dumps(name)})
m:SetAttribute("SnowflakeKey", `{_key(source)}:{{#m.Source}}`)
return "ok\"""")


def _key(source: str) -> str:
    return hashlib.sha256(source.encode()).hexdigest()[:16]


def install(client: StudioClient, module: Node, preview_script: str) -> None:
    """Send the effect to a staging place, check it, then swap it in at once.

    Every script carries a key of its source, so parts that are already in the place are copied, not sent.
    """
    name = json.dumps(module.name)
    scripts = [c for c in module.children if c.cls == "ModuleScript"]
    keys = {c.name: _key(c.props[0][2]) for c in scripts}
    kept = client.luau(f"""-- snowflake: begin
local HttpService = game:GetService("HttpService")
local storage = game:GetService("ServerStorage")
local old = storage:FindFirstChild("SnowflakeIncoming")
if old then old:Destroy() end
local main = Instance.new("ModuleScript")
main.Name = "SnowflakeIncoming"
main.Source = ""
main.Parent = storage
local kept = {{}}
local folder = game:GetService("ReplicatedStorage"):FindFirstChild("Snowflake")
local current = folder and folder:FindFirstChild({name})
for child, key in HttpService:JSONDecode({lua_string(json.dumps(keys))}) do
	local same = current and current:FindFirstChild(child)
	if same and same:GetAttribute("SnowflakeKey") == `{{key}}:{{#same.Source}}` then
		same:Clone().Parent = main
		table.insert(kept, child)
	end
end
return HttpService:JSONEncode(kept)""")
    write_source(client, 'game:GetService("ServerStorage").SnowflakeIncoming', module.name, module.props[0][2])
    for child in scripts:
        if child.name not in json.loads(kept):
            stage(client, "SnowflakeIncoming", child.name, child.props[0][2])
    if surfaces := {c.name: {name: uri for _, name, uri in c.props} for c in module.children if c not in scripts}:
        client.luau(f"""-- snowflake: surfaces
local parent = game:GetService("ServerStorage").SnowflakeIncoming
for name, maps in game:GetService("HttpService"):JSONDecode({lua_string(json.dumps(surfaces))}) do
	local surface = Instance.new("SurfaceAppearance")
	surface.Name = name
	for property, uri in maps do surface[property] = Content.fromUri(uri) end
	surface.Parent = parent
end
return "ok\"""")
    client.luau(f"""-- snowflake: commit
local history = game:GetService("ChangeHistoryService")
local replicated = game:GetService("ReplicatedStorage")
local scripts = game:GetService("StarterPlayer").StarterPlayerScripts
history:SetWaypoint("Before Snowflake preview")
local folder = replicated:FindFirstChild("Snowflake")
if not folder then
	folder = Instance.new("Folder")
	folder.Name = "Snowflake"
	folder.Parent = replicated
end
local old = folder:FindFirstChild({name})
if old then old.Parent = nil end
local main = game:GetService("ServerStorage").SnowflakeIncoming
main.Name = {name}
main.Parent = folder
local previous = scripts:FindFirstChild("SnowflakePreview")
if previous then previous.Parent = nil end
local preview = Instance.new("LocalScript")
preview.Name = "SnowflakePreview"
preview.Source = {lua_string(preview_script)}
preview.Parent = scripts
history:SetWaypoint("Snowflake preview")
return "ok\"""")


def owner(client: StudioClient) -> str:
    """The user or group that owns the open place, and with it everything uploaded from there."""
    kind, number, place = client.luau("""-- snowflake: owner
return `{game.CreatorType.Name},{game.CreatorId},{game.PlaceId}`""").strip().split(",")
    if not int(place) or not int(number):
        raise SnowflakeError.make("SF601", "The open place is not saved to Roblox yet, so uploads have no owner",
                                  hint="In Studio, use File > Save to Roblox, then try again")
    return f"{kind.lower()}:{number}"


UPLOAD = """-- snowflake: upload
local AssetService = game:GetService("AssetService")
local EncodingService = game:GetService("EncodingService")
local HttpService = game:GetService("HttpService")
local folder = game:GetService("ServerStorage").SnowflakeUpload
local data = HttpService:JSONDecode(__DATA__)
local object, assetType
if data.kind == "image" then
	local parts = {}
	for i = 1, data.chunks do
		parts[i] = require(folder:FindFirstChild(`{data.name}_{i}`))
	end
	local packed = EncodingService:Base64Decode(buffer.fromstring(table.concat(parts)))
	local pixels = EncodingService:DecompressBuffer(packed, Enum.CompressionAlgorithm.Zstd)
	local size = Vector2.new(data.width, data.height)
	object = AssetService:CreateEditableImage({ Size = size })
	object:WritePixelsBuffer(Vector2.zero, size, pixels)
	assetType = Enum.AssetType.Image
else
	local info = require(folder:FindFirstChild(`{data.name}_1`))
	object = AssetService:CreateEditableMesh()
	local vertices, normals, uvs = {}, {}, {}
	for i = 0, #info.uvs // 2 - 1 do
		local v, n, t = info.vertices, info.normals, info.uvs
		vertices[i + 1] = object:AddVertex(Vector3.new(v[i * 3 + 1], v[i * 3 + 2], v[i * 3 + 3]))
		normals[i + 1] = object:AddNormal(Vector3.new(n[i * 3 + 1], n[i * 3 + 2], n[i * 3 + 3]))
		uvs[i + 1] = object:AddUV(Vector2.new(t[i * 2 + 1], t[i * 2 + 2]))
	end
	for i = 1, #info.faces, 3 do
		local a, b, c = info.faces[i], info.faces[i + 1], info.faces[i + 2]
		local face = object:AddTriangle(vertices[a], vertices[b], vertices[c])
		object:SetFaceUVs(face, { uvs[a], uvs[b], uvs[c] })
		object:SetFaceNormals(face, { normals[a], normals[b], normals[c] })
	end
	assetType = Enum.AssetType.Mesh
end
local ok, result = pcall(function()
	return AssetService:CreatePlatformContentAsync(object, assetType, {
		Name = data.name,
		Description = "Made with Snowflake",
		CreatorId = game.CreatorId,
		CreatorType = if game.CreatorType == Enum.CreatorType.Group
			then Enum.AssetCreatorType.Group
			else Enum.AssetCreatorType.User,
	})
end)
object:Destroy()
if ok then
	return HttpService:JSONEncode({ uri = result.Uri })
elseif typeof(result) == "table" then
	return HttpService:JSONEncode({
		code = result.Code,
		message = result.Message,
		reason = result.Reason,
		retryable = result.Retryable,
		wait = result.RetryAfter,
	})
end
return HttpService:JSONEncode({ code = "Error", message = tostring(result) })"""


def upload(client: StudioClient, kind: str, name: str, sources: list[str], width: int = 0, height: int = 0,
           sleep: Callable[[float], None] = time.sleep) -> int:
    """Create one Roblox asset and return its id. Never repeats an upload that may have gone through."""
    client.luau("""-- snowflake: begin
local storage = game:GetService("ServerStorage")
local old = storage:FindFirstChild("SnowflakeUpload")
if old then old:Destroy() end
local folder = Instance.new("Folder")
folder.Name = "SnowflakeUpload"
folder.Parent = storage
return "ok\"""")
    try:
        for i, source in enumerate(sources, 1):
            stage(client, "SnowflakeUpload", f"{name}_{i}", source)
        data = json.dumps({"kind": kind, "name": name, "chunks": len(sources), "width": width, "height": height})
        for attempt in range(1, 5):
            text = client.luau(UPLOAD.replace("__DATA__", lua_string(data)))
            try:
                answer = json.loads(text)
            except ValueError:
                raise SnowflakeError.make("SF604", f"Studio gave an unclear answer about '{name}': {text}",
                                          hint=UNCLEAR) from None
            if match := re.match(r"rbxassetid://(\d+)", str(answer.get("uri"))):
                return int(match[1])
            code, message = answer.get("code"), f"{answer.get('code')}: {answer.get('message')}"
            if code == "RateLimited" and attempt < 4:
                sleep(min(float(answer.get("wait") or 60), 120))
            elif code == "UploadFailed" and answer.get("retryable") and attempt < 4:
                sleep(5)
            elif code == "UploadFailed" and not answer.get("retryable"):
                raise SnowflakeError.make("SF604", f"Roblox did not confirm '{name}': {message}", hint=UNCLEAR)
            else:
                hint = None
                if code == "NotAllowed":
                    hint = "In Studio, open MCP > MCP Permissions and allow asset:write, then try again"
                raise SnowflakeError.make("SF601", f"Roblox did not accept '{name}'. {message}", hint=hint)
        raise AssertionError("unreachable")
    finally:
        client.luau("""-- snowflake: cleanup
local folder = game:GetService("ServerStorage"):FindFirstChild("SnowflakeUpload")
if folder then folder:Destroy() end
return "ok\"""")


UNCLEAR = ("It may exist anyway. Look for it at https://create.roblox.com/dashboard/creations before publishing again, "
           "because another run uploads it a second time")


def remove(client: StudioClient, effect: str) -> None:
    client.luau(f"""-- snowflake: remove
local history = game:GetService("ChangeHistoryService")
history:SetWaypoint("Before removing Snowflake preview")
local preview = game:GetService("StarterPlayer").StarterPlayerScripts:FindFirstChild("SnowflakePreview")
if preview then preview.Parent = nil end
local folder = game:GetService("ReplicatedStorage"):FindFirstChild("Snowflake")
local module = folder and folder:FindFirstChild({json.dumps(effect)})
if module then module.Parent = nil end
if folder and #folder:GetChildren() == 0 then folder.Parent = nil end
history:SetWaypoint("Removed Snowflake preview")
return "ok\"""")


STATUS = """-- snowflake: status
local player = game:GetService("Players").LocalPlayer
local gui = player and player:FindFirstChild("PlayerGui") and player.PlayerGui:FindFirstChild("SnowflakePreview")
return gui and gui:GetAttribute("Status") or "starting\""""


def start(client: StudioClient, patience: float = 60, sleep: Callable[[float], None] = time.sleep) -> None:
    """Start a playtest and wait until the preview script has loaded the effect."""
    client.call("start_stop_play", is_start=True)
    deadline = time.monotonic() + patience
    status = "starting"
    while time.monotonic() < deadline:
        sleep(1)
        try:
            status = client.luau(STATUS, "Client").strip()
        except SnowflakeError:
            continue  # the client is not up yet
        if status == "ready":
            return
        if status != "starting":
            client.call("start_stop_play", is_start=False)
            hint = None
            if "not accessible" in status:
                hint = "In Studio, turn on Allow Mesh / Image APIs in Experience Settings > Security, then try again"
            raise SnowflakeError.make("SF504", f"The effect failed to load in Studio: {status}", hint=hint)
    raise SnowflakeError.make("SF504", "The effect did not finish loading in the playtest",
                              hint="Look at the Output window in Studio")


class LiveUpdate:
    """Replaces the effect in a running playtest, sending only the textures that changed."""

    def __init__(self, client: StudioClient, module_name: str, pixels: dict[str, list[str]]):
        self.client, self.name, self.sent, self.count = client, module_name, dict(pixels), 0

    def _value(self, name: str, text: str) -> None:
        length = "0"
        for i in range(0, len(text), PIECE):
            length = self.client.luau(f"""-- snowflake: value
local folder = game:GetService("ReplicatedStorage").SnowflakeUpdate
local v = folder:FindFirstChild({json.dumps(name)})
if not v then
	v = Instance.new("StringValue")
	v.Name = {json.dumps(name)}
	v.Parent = folder
end
v.Value ..= {lua_string(text[i : i + PIECE])}
return #v.Value""", "Client")
        if length.strip() != str(len(text.encode())):
            raise SnowflakeError.make("SF502", f"Studio stored {length} of {len(text)} characters of {name}")

    def push(self, data: dict[str, Any], pixels: dict[str, list[str]], patience: float = 30,
             sleep: Callable[[float], None] = time.sleep) -> int:
        """Returns how many textures were sent. Raises when no playtest is running."""
        changed = [k for k, v in pixels.items() if self.sent.get(k) != v]
        old = json.dumps([k for k in {*self.sent, *pixels} if k in changed or k not in pixels])
        self.client.luau(f"""-- snowflake: update
local storage = game:GetService("ReplicatedStorage")
local folder = storage:FindFirstChild("SnowflakeUpdate")
if not folder then
	folder = Instance.new("Folder")
	folder.Name = "SnowflakeUpdate"
	for _, child in storage.Snowflake:FindFirstChild({json.dumps(self.name)}):GetChildren() do
		if string.sub(child.Name, 1, 8) == "Texture_" then child:Clone().Parent = folder end
	end
	folder.Parent = storage
end
local stale = {{}}
for _, id in game:GetService("HttpService"):JSONDecode({lua_string(old)}) do stale[id] = true end
for _, child in folder:GetChildren() do
	local id = string.match(child.Name, "^Texture_(.+)_%d+$")
	if not id or stale[id] then child:Destroy() end
end
return "ok\"""", "Client")
        for tid in changed:
            for i, part in enumerate(pixels[tid], 1):
                self._value(f"Texture_{tid}_{i}", part)
        text = json.dumps(data, separators=(",", ":"), default=lambda v: v.item())
        parts = [text[i : i + PIECE] for i in range(0, len(text), PIECE)]
        for i, part in enumerate(parts, 1):
            self._value(f"Data_{i}", part)
        self.sent, self.count = dict(pixels), self.count + 1
        self.client.luau(f"""-- snowflake: swap
game:GetService("ReplicatedStorage").SnowflakeUpdate:SetAttribute("DataParts", {len(parts)})
local gui = game:GetService("Players").LocalPlayer.PlayerGui.SnowflakePreview
gui:SetAttribute("Status", "updating")
gui:SetAttribute("Update", {self.count})
return "ok\"""", "Client")
        deadline = time.monotonic() + patience
        while time.monotonic() < deadline:
            status = self.client.luau(STATUS, "Client").strip()
            if status == f"updated {self.count}":
                return len(changed)
            if status != "updating":
                raise SnowflakeError.make("SF504", f"The new version failed to load in Studio: {status}")
            sleep(0.3)
        raise SnowflakeError.make("SF504", "The new version did not finish loading in the playtest")


def profile(client: StudioClient, copies: int, patience: float = 60,
            sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Measure a running playtest without the effect and with several copies of it."""
    gui = 'game:GetService("Players").LocalPlayer.PlayerGui.SnowflakePreview'
    client.luau(f"""-- snowflake: profile
{gui}:SetAttribute("ProfileResult", nil)
{gui}:SetAttribute("Profile", nil)
{gui}:SetAttribute("Profile", {copies})
return "ok\"""", "Client")
    deadline = time.monotonic() + patience
    while time.monotonic() < deadline:
        sleep(1)
        text = client.luau(f'-- snowflake: result\nreturn {gui}:GetAttribute("ProfileResult") or ""', "Client").strip()
        if text:
            result = json.loads(text)
            if "problem" in result:
                raise SnowflakeError.make("SF504", f"The effect failed while it was measured: {result['problem']}")
            return result
    raise SnowflakeError.make("SF504", "The measurement did not finish", hint="Look at the Output window in Studio")


def capture(client: StudioClient, times: list[float], camera: str, folder: Path, warm_up: float = 0) -> list[Path]:
    """Freeze the effect at each time and save what Studio draws."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for index, at in enumerate(times, 1):
        raw = client.luau(f"""-- snowflake: freeze
local gui = game:GetService("Players").LocalPlayer.PlayerGui.SnowflakePreview
gui:SetAttribute("Freeze", {at:.4f})
task.wait({at + warm_up + 0.8:.4f}) -- it plays up to that moment; then let the lighting settle
return gui:GetAttribute("Origin")""", "Client")
        x, y, z, yaw = (float(v) for v in raw.split(","))
        eye, target = (rotation(0, yaw, 0) @ np.array(p, float) + [x, y, z] for p in CAMERAS[camera])
        content = client.call("screen_capture", capture_id=f"Snowflake_{index}", datamodel_type="Client",
                              camera_position=eye.round(3).tolist(), look_at_position=target.round(3).tolist())
        image = next((c for c in content if c.get("type") == "image"), None)
        if image:
            suffix = {"image/jpeg": "jpg", "image/webp": "webp"}.get(image.get("mimeType"), "png")
            paths.append(folder / f"{index:02d}_{at:.2f}s.{suffix}")
            paths[-1].write_bytes(base64.b64decode(image["data"]))
    client.luau("""-- snowflake: release
game:GetService("Players").LocalPlayer.PlayerGui.SnowflakePreview:SetAttribute("Freeze", nil)
return "ok\"""", "Client")
    return paths
