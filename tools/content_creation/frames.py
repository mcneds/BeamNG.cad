"""Encode BGR animation frames as a silent H.264 shot, staged beside its destination."""
from pathlib import Path
import os
import subprocess
from tempfile import TemporaryDirectory

import numpy as np


def write_clip(output, seconds, draw, size=(1280, 720), fps=30):
    width, height = size
    count = round(seconds * fps)
    if count < 1:
        raise ValueError("Clip must include at least one frame")
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "shot.mp4"
        command = ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pixel_format", "bgr24",
                   "-video_size", f"{width}x{height}", "-framerate", str(fps), "-i", "-",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", str(stage)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as pipe:
            try:
                for i in range(count):
                    image = draw(i / fps, i / max(1, count - 1))
                    if image.shape != (height, width, 3) or image.dtype != np.uint8:
                        raise ValueError(f"Unexpected image format on frame {i}")
                    pipe.stdin.write(image.tobytes())
            finally:
                pipe.stdin.close()
        if pipe.returncode:
            raise RuntimeError(f"FFmpeg exited {pipe.returncode}")
        os.link(stage, output)


def caption(image, text, xy, scale=.72, color=(225, 238, 235)):
    import cv2
    cv2.putText(image, text, xy, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)
