"""Exercise recovered recording tools with synthetic media and competing outputs."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

TOOLS = Path(__file__).resolve().parents[1] / "tools" / "content_creation"
sys.path.insert(0, str(TOOLS))
try:
    import frames
    import recording_kit
    import voiceover
finally:
    sys.path.remove(str(TOOLS))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools required")
class ContentCreationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def picture(self, seconds=3):
        path = self.root / "picture.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=16x16:r=30",
                        "-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
                       check=True)
        return path

    def test_locked_picture_kit_preserves_explicit_and_default_pauses(self):
        picture = self.picture()
        for cue, timestamp in [({"pause": 1}, "00:00:02,000"), ({}, "00:00:01,120")]:
            with self.subTest(cue=cue):
                manifest = self.root / "manifest.json"
                manifest.write_text(json.dumps({"title": "Synthetic", "wpm": 60, "shots": [{
                    "title": "Shot", "duration": 3,
                    "phrases": [{"at": 0, "text": "First"}, {"text": "Second", **cue}],
                }]}), encoding="utf8")
                output = self.root / ("explicit" if cue else "default")
                recording_kit.build(manifest, picture, output)
                self.assertIn(timestamp + " -->", (output / "Voiceover-guide.srt").read_text())

    def test_render_preserves_destination_created_during_encoding(self):
        output = self.root / "render.mp4"
        def draw(*_):
            output.write_bytes(b"competing render")
            return np.zeros((16, 16, 3), dtype=np.uint8)
        with self.assertRaises(FileExistsError):
            frames.write_clip(output, 1, draw, size=(16, 16), fps=1)
        self.assertEqual(output.read_bytes(), b"competing render")
        self.assertEqual(list(self.root.iterdir()), [output])

    def test_narration_preserves_destination_created_after_validation(self):
        picture = self.picture(1)
        take = self.root / "take.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:sample_rate=48000:duration=1", str(take)], check=True)
        report, duration = voiceover.measure(take)
        output = self.root / "narrated.mp4"
        real_run = subprocess.run
        def completed_validation(command, *args, **kwargs):
            result = real_run(command, *args, **kwargs)
            if "-xerror" in command:
                output.write_bytes(b"competing narration")
            return result
        with patch.object(voiceover.subprocess, "run", side_effect=completed_validation):
            with self.assertRaises(FileExistsError):
                voiceover.export(picture, take, output, report, duration, -3, [])
        self.assertEqual(output.read_bytes(), b"competing narration")
        self.assertEqual(set(self.root.iterdir()), {picture, take, output})


if __name__ == "__main__":
    unittest.main()
