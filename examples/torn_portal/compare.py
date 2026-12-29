"""Compares two versions of the portal: python compare.py before.sfx.yaml after.sfx.yaml [folder for the pictures]

`before` may also be the folder with the pictures of an earlier run. Both are drawn from two sides, at several moments, at the size of a PC and of a phone. It prints how far apart the pictures are:
`all` over every pixel that the effect touches, and `worst` in the square of 16 pixels that differs most. 0 is the same picture.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

SIZES = {"pc": (1280, 720), "phone": (844, 390)}
MOMENTS = (0.7, 1.7, 3.0, 5.7, 6.4)
VIEWS = (-.4, .3)


def draw(job):
    import look

    path, size, time, folder = job
    r = look.renderer(Path(path), SIZES[size])
    out = []
    for angle in VIEWS:
        r.angle = angle
        image = r.frame(time)
        if folder:
            image.save(Path(folder) / f"{Path(path).name.split('.')[0]}_{size}_{time:g}_{'left' if angle < 0 else 'right'}.png")
        out.append(np.asarray(image, np.float32) / 255)
    return np.stack(out)


def saved(folder, name, size, time):
    from PIL import Image

    return np.stack([np.asarray(Image.open(Path(folder) / f"{name}_{size}_{time:g}_{side}.png"), np.float32) / 255 for side in ("left", "right")])


def main(before, after, folder=None, jobs=3):
    if folder:
        Path(folder).mkdir(parents=True, exist_ok=True)
    work = [(p, s, t, folder) for s in SIZES for t in MOMENTS for p in ([after] if Path(before).is_dir() else [before, after])]
    with ProcessPoolExecutor(jobs) as pool:
        pictures = list(pool.map(draw, work))
    if Path(before).is_dir():
        name = next(Path(before).glob("*.png")).name.split("_")[0]
        pictures = [p for (_, s, t, _), new in zip(work, pictures) for p in (saved(before, name, s, t), new)]
    for k, size in enumerate(SIZES):
        rows = pictures[k * 2 * len(MOMENTS):(k + 1) * 2 * len(MOMENTS)]
        a, b = np.concatenate(rows[::2]), np.concatenate(rows[1::2])
        off = np.abs(a - b).mean(-1)
        touched = a.max(-1) > .16
        h, w = (n // 16 * 16 for n in off.shape[1:])
        squares = off[:, :h, :w].reshape(len(off), h // 16, 16, w // 16, 16).mean((2, 4))
        print(f"{size:<6} all {np.sqrt((off[touched] ** 2).mean()):.4f}   worst {squares.max():.4f}", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
