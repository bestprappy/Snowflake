"""Uploads a sound through Roblox's Open Cloud, for people who set an API key. Studio's scripts may not upload sounds."""

from __future__ import annotations

import json
import os
import secrets
import time
import urllib.error
import urllib.request
from typing import Any

from .diagnostics import SnowflakeError

KEY = "ROBLOX_API_KEY"  # the environment variable; the key itself is never stored or shown
URL = "https://apis.roblox.com/assets/v1/"


class _Stay(urllib.request.HTTPRedirectHandler):
    """The key belongs to one server, so do not carry it to another."""

    def redirect_request(self, *_):
        return None


def available() -> bool:
    return bool(os.environ.get(KEY))


def _call(path: str, body: bytes | None = None, kind: str = "") -> dict[str, Any]:
    key = os.environ.get(KEY, "")
    headers = {"x-api-key": key, "User-Agent": "snowflake-vfx"} | ({"Content-Type": kind} if kind else {})
    try:
        request = urllib.request.Request(URL + path, body, headers)
        with urllib.request.build_opener(_Stay).open(request, timeout=60) as answer:
            return json.loads(answer.read())
    except urllib.error.HTTPError as err:
        text = err.read(2000).decode("utf-8", "replace")
        reason = f"Roblox answered {err.code}: {text}"
    except (OSError, ValueError) as err:
        reason = str(err)
    raise SnowflakeError.make("SF703", f"The sound was not uploaded. {reason}".replace(key, "<key>") if key else reason,
                              hint="Check that the API key may read and write assets, or import the WAV by hand")


def upload_sound(name: str, wav: bytes, owner: str, wait: float = 2.0) -> int:
    """Creates a permanent audio asset and returns its id. `owner` is `user:<id>` or `group:<id>`."""
    kind, number = owner.split(":")
    about = {"assetType": "Audio", "displayName": name[:50], "description": "Made with Snowflake",
             "creationContext": {"creator": {f"{kind}Id": number}}}
    edge = secrets.token_hex(16)
    body = b"".join([
        f'--{edge}\r\nContent-Disposition: form-data; name="request"\r\n\r\n{json.dumps(about)}\r\n'.encode(),
        f'--{edge}\r\nContent-Disposition: form-data; name="fileContent"; filename="sound.wav"\r\n'
        f"Content-Type: audio/wav\r\n\r\n".encode(), wav, f"\r\n--{edge}--\r\n".encode()])
    answer = _call("assets", body, f"multipart/form-data; boundary={edge}")
    for _ in range(60):
        if answer.get("done"):
            break
        time.sleep(wait)
        answer = _call("operations/" + str(answer.get("path", "")).rsplit("/", 1)[-1])
    asset = answer.get("response", {}).get("assetId")
    if not asset:
        raise SnowflakeError.make("SF703", f"Roblox did not finish the sound: {answer.get('error') or 'no answer in time'}",
                                  hint="Look for it in the Creator Dashboard before you try again")
    return int(asset)
