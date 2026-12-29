"""Draws the portal with the camera of the approved offline test, to compare them.

python look.py out.png 0.9 3.0 ...      one picture for each moment, from two sides
python look.py out.mp4                  a video in which the camera swings around the portal, as in the test
"""

import math
import sys
from pathlib import Path

import numpy as np
from make_effect import EFFECT, LENGTH, OUT, PLACE
from make_effect import SIZE as SCALE
from PIL import Image

from snowflake_vfx import project, render
from snowflake_vfx.build import Result
from snowflake_vfx.cache import Cache

SIZE = (800, 540)
FOV = math.degrees(2 * math.atan(1.15 / 2 * SIZE[1] / SIZE[0]))
standing = render.figure


def camera(angle):
    eye, at = [1.5 + 14 * math.sin(angle), 4.9, 14 * math.cos(angle)], [1.2, 3.35, .5]
    return PLACE + np.multiply(eye, SCALE), PLACE + np.multiply(at, SCALE), FOV


class Look(render.Renderer):
    angle = -.12

    def _shot(self, story):
        self.aim(*camera(self.angle))


def aside(lift, *more):
    """The caster steps aside, to where the test had them, so that they do not hide the portal."""
    step = PLACE + [-3.5 * SCALE, 3.0, 3.2 * SCALE]
    return [(np.add(lo, step), np.add(hi, step), color, None, None) for lo, hi, color, *_ in standing(0)]


def renderer(path=OUT, size=SIZE):
    render.figure = aside
    look = Look(Result(project.load_effect(path), cache=Cache(Path(__file__).parent / "build/cache")).build, *size)
    look.shots = [None]  # so that it asks for the camera in every frame
    look._shake = lambda story: None
    return look


def begin():
    global worker
    worker = renderer()


def picture(at):
    time, worker.angle = at
    return worker.frame(time)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix == ".mp4":
        import subprocess
        from concurrent.futures import ProcessPoolExecutor

        fps = 24
        times = [(i / fps, -.12 + .42 * math.sin(i / fps / LENGTH * 4 * math.pi)) for i in range(round(EFFECT["duration"] * fps))]
        command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "{}x{}".format(*SIZE), "-r", str(fps), "-i", "-",
                   "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
            with ProcessPoolExecutor(4, initializer=begin) as pool:
                for image in pool.map(picture, times, chunksize=4):
                    encoder.stdin.write(image.tobytes())
            encoder.stdin.close()
    else:
        begin()
        moments = [float(t) for t in sys.argv[2:]] or [1.6, 3.0]
        sheet = Image.new("RGB", (SIZE[0] * 2, SIZE[1] * len(moments)))
        for i, t in enumerate(moments):
            for j, angle in enumerate((-.4, .3)):
                sheet.paste(picture((t, angle)), (SIZE[0] * j, SIZE[1] * i))
        sheet.save(out)
