"""Live preview: talks to the MCP server built into Roblox Studio.

Snowflake only ever touches two things in the open place: `ReplicatedStorage.Snowflake.<effect>` and the
`SnowflakePreview` LocalScript in StarterPlayerScripts. Both can be undone in Studio with Ctrl+Z.
"""

from __future__ import annotations

import base64
import json
import os
import platform
import queue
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


def install(client: StudioClient, module: Node, preview_script: str) -> None:
    """Send the effect in pieces to a staging folder, check it, then swap it in at once."""
    sources: list[tuple[str, str]] = [("", module.props[0][2])] + [(c.name, c.props[0][2]) for c in module.children]
    name = json.dumps(module.name)
    client.luau("""-- snowflake: begin
local storage = game:GetService("ServerStorage")
local old = storage:FindFirstChild("SnowflakeIncoming")
if old then old:Destroy() end
local main = Instance.new("ModuleScript")
main.Name = "SnowflakeIncoming"
main.Source = ""
main.Parent = storage
return "ok\"""")
    for child, source in sources:
        find = 'game:GetService("ServerStorage").SnowflakeIncoming'
        if child:
            client.luau(f"""-- snowflake: module
local m = Instance.new("ModuleScript")
m.Name = {json.dumps(child)}
m.Source = ""
m.Parent = {find}
return "ok\"""")
            find += f":FindFirstChild({json.dumps(child)})"
        length = "0"
        for i in range(0, len(source), PIECE):
            length = client.luau(f"-- snowflake: append\nlocal m = {find}\nm.Source ..= "
                                 f"{lua_string(source[i : i + PIECE])}\nreturn #m.Source")
        if length.strip() != str(len(source.encode())):
            raise SnowflakeError.make("SF502", f"Studio stored {length} of {len(source)} characters of "
                                      f"{child or module.name}; nothing was replaced")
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


def capture(client: StudioClient, times: list[float], camera: str, folder: Path) -> list[Path]:
    """Freeze the effect at each time and save what Studio draws."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for index, at in enumerate(times, 1):
        raw = client.luau(f"""-- snowflake: freeze
local gui = game:GetService("Players").LocalPlayer.PlayerGui.SnowflakePreview
gui:SetAttribute("Freeze", {at:.4f})
task.wait(0.8) -- lighting and bloom need a moment to settle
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
