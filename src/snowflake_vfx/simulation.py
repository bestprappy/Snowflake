"""A small 2D fluid solver (stable fluids) that bakes smoke and fire into flipbook frames."""

from __future__ import annotations

import numpy as np

from .noise import fbm, grid, smoothstep


def _advect(fields: list[np.ndarray], vx, vy, dt: float, xp=np) -> list[np.ndarray]:
    """Semi-Lagrangian advection with bilinear sampling; the domain wraps."""
    h, w = vx.shape
    y, x = xp.mgrid[0:h, 0:w].astype(np.float32)
    x, y = x - dt * vx, y - dt * vy
    x0, y0 = xp.floor(x), xp.floor(y)
    fx, fy = x - x0, y - y0
    xa, ya = x0.astype(np.int32) % w, y0.astype(np.int32) % h
    xb, yb = (xa + 1) % w, (ya + 1) % h
    return [(f[ya, xa] * (1 - fx) + f[ya, xb] * fx) * (1 - fy) + (f[yb, xa] * (1 - fx) + f[yb, xb] * fx) * fy
            for f in fields]


def _project(vx, vy, xp=np):
    """Remove divergence exactly, in frequency space."""
    h, w = vx.shape
    kx, ky = xp.meshgrid(xp.fft.rfftfreq(w).astype(np.float32), xp.fft.fftfreq(h).astype(np.float32))
    k2 = kx**2 + ky**2
    k2[0, 0] = 1
    fx, fy = xp.fft.rfft2(vx), xp.fft.rfft2(vy)
    d = (kx * fx + ky * fy) / k2
    return (xp.fft.irfft2(fx - kx * d, (h, w)).astype(np.float32),
            xp.fft.irfft2(fy - ky * d, (h, w)).astype(np.float32))


def _confine(vx, vy, strength: float, dt: float, xp=np):
    """Vorticity confinement: put back the small swirls that advection smooths away."""
    def ddx(f):
        return (xp.roll(f, -1, 1) - xp.roll(f, 1, 1)) / 2

    def ddy(f):
        return (xp.roll(f, -1, 0) - xp.roll(f, 1, 0)) / 2

    curl = ddx(vy) - ddy(vx)
    mag = xp.abs(curl)
    gx, gy = ddx(mag), ddy(mag)
    n = xp.hypot(gx, gy) + 1e-4
    return vx + dt * strength * gy / n * curl, vy - dt * strength * gx / n * curl


def simulate(kind: str, frames: int, resolution: int, seed: int, turbulence=1.0, buoyancy=1.0,
             substeps: int = 4, xp=np) -> tuple[np.ndarray, np.ndarray]:
    """Run the solver. Returns (intensity, alpha), each (frames, resolution, resolution) in 0..1.

    Smoke starts as an expanding puff; fire burns upward from a source near the bottom.
    The last frames always fade out, so a one-shot flipbook never pops.
    """
    n = min(resolution, 192)  # the solver grid; frames are resampled when a larger size is asked for
    rng = np.random.default_rng([seed, 4])
    u, v = grid(n, n)
    x, y = u * 2 - 1, v * 2 - 1
    r = np.hypot(x, y)
    n1, n2, n3 = (fbm(u, v, 4, 4, rng, 4) for _ in range(3))
    fire = kind == "fire"
    speed = n / 60.0  # velocities are in cells per step; keep motion independent of the grid size
    if fire:
        source = smoothstep(0.34, 0.0, np.hypot(x * 1.1, (y - 0.62) * 1.7) + n1 * 0.12)
        density, heat = source * 0.6, source.copy()
        vx, vy = n2 * speed * 0.8 * turbulence, n3 * speed * 0.8 * turbulence - source * speed
    else:
        source = smoothstep(0.50, 0.10, r + n1 * 0.40)
        density, heat = source * 1.5, source.copy()
        vx, vy = n2 * speed * 2.6 * turbulence, n3 * speed * 2.6 * turbulence
    window = 1 - smoothstep(0.72, 0.98, np.maximum(np.abs(x), np.abs(y)))
    window = window * (1 - smoothstep(0.80, 1.0, r)) if not fire else window

    # The solver keeps the flow divergence-free, so the puff's outward growth is carried separately.
    grow = 0.0 if fire else speed * 1.5
    out_x, out_y = x / (r + 0.25), y / (r + 0.25)

    if xp is not np:
        # Seed on the host for reproducibility. Keep all substeps resident on the device.
        vx, vy, heat, density, source, window, n1, out_x, out_y = map(
            xp.asarray, (vx, vy, heat, density, source, window, n1, out_x, out_y)
        )
    intensity, alpha = [], []
    for f in range(frames):
        t = f / (frames - 1)
        fade = 1 - smoothstep(0.45 if not fire else 0.6, 1.0, np.float32(t))
        d = density * window
        if fire:
            i = xp.clip(heat * 1.15, 0, 1)
            a = xp.clip(1 - xp.exp(-3.2 * heat * window - 0.5 * d), 0, 1) * fade
        else:
            # Cheap self-shadowing: smoke below other smoke receives less light.
            above = xp.cumsum(d, 0) * (2.4 / n)
            light = xp.exp(-above * 1.1)
            i = xp.clip(0.22 + 0.62 * light + 0.35 * (d - xp.roll(d, (3, 2), (0, 1))), 0, 1)
            a = xp.clip(1 - xp.exp(-2.1 * d), 0, 1) * fade
        intensity.append(i)
        alpha.append(a)
        for _ in range(substeps):
            dt = 1.0 / substeps * (24 / max(frames, 12))
            lift = (heat * 1.4 if fire else density * 0.12) * speed * buoyancy
            vy = vy - dt * lift
            vx, vy = _confine(vx, vy, 0.55 * turbulence, dt * speed, xp)
            vx, vy = _project(vx, vy, xp)
            if fire:
                burn = 0.55 * dt * (1 - smoothstep(0.55, 0.9, np.float32(t)))
                flicker = 0.75 + 0.5 * xp.roll(n1, int(t * n * 1.7), 0)
                heat, density = heat + source * burn * flicker, density + source * burn * 0.5
            vx, vy, density, heat = _advect([vx, vy, density, heat], vx + out_x * grow, vy + out_y * grow,
                                           dt * 1.5, xp)
            grow *= np.float32(np.exp(-dt * 0.22))
            damp = np.float32(np.exp(-dt * (0.10 if not fire else 0.12)))
            vx, vy = vx * damp, vy * damp
            heat = heat * np.float32(np.exp(-dt * (0.20 if fire else 0.12)))
            density = density * np.float32(np.exp(-dt * 0.05))
    out_i, out_a = xp.stack(intensity), xp.stack(alpha)
    if xp is not np:
        out_i, out_a = xp.asnumpy(out_i), xp.asnumpy(out_a)
    if n != resolution:
        out_i, out_a = _resize(out_i, resolution), _resize(out_a, resolution)
    return out_i, out_a


def trimmed(intensity: np.ndarray, alpha: np.ndarray, size: int) -> tuple[np.ndarray, np.ndarray]:
    """Cuts away the border that stays empty in every frame, and brings the frames to `size` pixels."""
    n, seen = alpha.shape[1], alpha.max(0) > 0.02
    if not seen.any():
        return _resize(intensity, size), _resize(alpha, size)
    ys, xs = np.flatnonzero(seen.any(1)), np.flatnonzero(seen.any(0))
    side = min(n, int(max(np.ptp(ys), np.ptp(xs)) * 1.08) + 3)
    top, left = (int(np.clip((a.min() + a.max() + 1 - side) // 2, 0, n - side)) for a in (ys, xs))
    cut = np.s_[:, top:top + side, left:left + side]
    return _resize(intensity[cut], size), _resize(alpha[cut], size)


def _resize(stack: np.ndarray, size: int) -> np.ndarray:
    from PIL import Image

    return np.stack([np.clip(np.asarray(Image.fromarray(s.astype(np.float32)).resize((size, size), Image.BICUBIC)),
                             0, 1) for s in stack])


def sheet_layout(frames: int, resolution: int, limit: int = 1024) -> tuple[int, int, int]:
    """Columns, rows and frame size that fit one square-ish sheet within the size limit."""
    cols = int(np.ceil(np.sqrt(frames)))
    rows = -(-frames // cols)
    return cols, rows, min(resolution, limit // cols)


def pack(frames_rgba: np.ndarray, cols: int, rows: int) -> np.ndarray:
    n, h, w, _ = frames_rgba.shape
    sheet = np.zeros((rows * h, cols * w, 4), np.uint8)
    for i in range(n):
        y, x = (i // cols) * h, (i % cols) * w
        sheet[y : y + h, x : x + w] = frames_rgba[i]
    return sheet
