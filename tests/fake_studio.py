"""Stands in for Studio's MCP server. Answers with the shapes that Studio 0.751 returned."""

import base64
import hashlib
import json
import re
import sys
from pathlib import Path

log = Path(sys.argv[1])
mode, count, status = sys.argv[2], int(sys.argv[3]), sys.argv[4]
sources: dict[str, str] = {}  # being sent
installed: dict[str, str] = {}
values: dict[str, str] = {}  # StringValues of a live update
playing = mode != "Edit"


def luau(code: str, model: str) -> tuple[str, bool]:
    global status
    if model == "Client" and not playing:
        return "Client datamodel is not available in Edit mode", True
    op = re.match(r"-- snowflake: (\w+)", code).group(1)
    if op == "append":
        if model == "Client":
            return "0", True
        child = re.search(r'FindFirstChild\("(\w+)"\)\nm\.', code)
        piece = re.search(r"\.\.= \[(=+)\[\n(.*)\]\1\]\nreturn #m\.Source$", code, re.DOTALL).group(2)
        name = child.group(1) if child else "main"
        sources[name] = sources.get(name, "") + piece
        return str(len(sources[name].encode())), False
    if op == "commit":
        log.with_name("sources.json").write_text(json.dumps(sources), encoding="utf-8")
        installed.update(sources)
    if op == "begin" and "JSONDecode" in code:
        keys = json.loads(re.search(r"JSONDecode\(\[=+\[\n(.*?)\]=+\]\)", code, re.DOTALL).group(1))
        sources.clear()
        kept = [c for c, k in keys.items() if installed.get(c) and hashlib.sha256(installed[c].encode()).hexdigest()[:16] == k]
        sources.update({c: installed[c] for c in kept})
        return json.dumps(kept), False
    if op == "value":
        name = re.search(r'v\.Name = "(\w+)"', code).group(1)
        values[name] = values.get(name, "") + re.search(r"\.\.= \[(=+)\[\n(.*)\]\1\]\nreturn", code, re.DOTALL).group(2)
        return str(len(values[name])), False
    if op == "update":
        values.clear()
    if op == "swap":
        update = re.search(r'"Update", (\d+)', code).group(1)
        log.with_name(f"update{update}.json").write_text(json.dumps(values), encoding="utf-8")
        status = f"updated {update}"
        return "ok", False
    if op == "upload":
        data = json.loads(re.search(r"JSONDecode\(\[=+\[\n(.*?)\]=+\]\)", code, re.DOTALL).group(1))
        done = log.with_name("uploads.jsonl")
        count = len(done.read_text().splitlines()) if done.exists() else 0
        if status.startswith("fail") and count == 2:
            return status.removeprefix("fail "), False
        with done.open("a") as f:
            f.write(json.dumps([data["kind"], data["name"], [sources[f"{data['name']}_{i + 1}"]
                                                            for i in range(data["chunks"])]]) + "\n")
        return json.dumps({"uri": f"rbxassetid://{9000 + count}&version=1"}), False
    if op == "owner":
        return "User,77,0" if status == "unsaved" else "User,77,5", False
    if op == "result":
        side = {"cpu": {"median": 2, "p95": 3}, "gpu": {"median": 1, "p95": 2}, "frame": {"median": 16.6, "p95": 17},
                "draws": 20, "triangles": 100, "frames": 100}
        return json.dumps({"copies": 5, "empty": side, "playing": side | {"draws": 70, "cpu": {"median": 4, "p95": 5}},
                           "script": {"mean": 1.0, "worst": 2.5}, "load_seconds": 0.4}), False
    return {"status": status, "freeze": "10,3,-5,0.5"}.get(op, "ok"), False


for line in sys.stdin:
    message = json.loads(line)
    if "id" not in message:
        continue
    if message["method"] == "initialize":
        print("a log line that is not JSON", flush=True)
        result = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "RobloxStudio"}}
    else:
        tool, args = message["params"]["name"], message["params"]["arguments"]
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps([tool, {k: v if k != "code" else v[:60] for k, v in args.items()}]) + "\n")
        failed, content = False, []
        if tool == "list_roblox_studios":
            text = json.dumps({"studios": [{"id": f"id-{i}", "name": f"Game {i} (placeId: {i})", "placeId": i,
                                            "mode": "Play" if playing else "Edit"} for i in range(count)]})
        elif args.get("studio_id") != "id-0":
            text, failed = "unknown studio", True
        elif tool == "execute_luau":
            text, failed = luau(args["code"], args["datamodel_type"])
        elif tool == "start_stop_play":
            playing = args["is_start"]
            text = "ok"
        elif tool == "screen_capture":
            text = "captured"
            content = [{"type": "image", "mimeType": "image/png", "data": base64.b64encode(b"pixels").decode()}]
        result = {"content": [*content, {"type": "text", "text": text}], "isError": failed}
    print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}), flush=True)
