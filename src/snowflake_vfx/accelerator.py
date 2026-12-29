"""Optional per-bake CUDA context. No device initialization for ordinary CPU builds."""
from contextvars import ContextVar

from .diagnostics import SnowflakeError

_backend = ContextVar("snowflake_backend", default=None)
TEXTURES = frozenset({"glow", "spark", "noise", "smoke", "streak", "rift", "ember_sky"})


def device():
    return _backend.get()


def _cuda():
    import cupy

    if not cupy.cuda.runtime.getDeviceCount():
        raise RuntimeError("no CUDA device detected")
    return cupy


class DeviceFailure(Exception):
    pass


def compute(fn, *args, **kwargs):
    """Only failures inside the device kernel or transfer are eligible for a CPU retry."""
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        raise DeviceFailure(str(exc)) from exc


def bake(mode, compile_effect):
    if mode not in ("auto", "cpu", "gpu"):
        raise SnowflakeError.make("SF005", "Choose --device auto, cpu or gpu")
    if mode == "cpu":
        return compile_effect(), "cpu", None
    reason = None
    try:
        xp = compute(_cuda)
        token = _backend.set(xp)
        try:
            result = compile_effect()
        finally:
            _backend.reset(token)
        return result, "gpu", None
    except DeviceFailure as exc:
        if mode == "gpu":
            raise SnowflakeError.make("SF005", f"CUDA failed: {exc}", hint="Install the gpu extra or use auto") from exc
        reason = str(exc)
    return compile_effect(), "cpu", reason
