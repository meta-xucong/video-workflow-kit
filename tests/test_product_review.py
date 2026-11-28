import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from product_video.review import read_command
from product_video.voice_cache import voice_cache_key


class ReviewTests(unittest.TestCase):
    def test_prepare_requires_explicit_argv(self):
        self.assertIsNone(read_command(None))
        self.assertEqual(read_command('["python","my adapter.py"]'), ["python", "my adapter.py"])
        for bad in ('"python x.py"', '[]', '[5]', '[""]', '{"argv":[]}', 'oops', '["\\u0000"]'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                read_command(bad)

    def test_cache_tracks_effective_synthesis_only(self):
        base = dict(provider="offline", engine="v1", voice="A", spoken_text="重庆", options={"rate": 10, "format": "wav"})
        first = voice_cache_key(**base)
        self.assertEqual(first, voice_cache_key(**dict(base, options={"format": "wav", "rate": 10})))
        for k, v in (("provider", "other"), ("engine", "v2"), ("voice", "B"), ("spoken_text", "重 庆"),
                     ("options", {"rate": 8, "format": "wav"})):
            with self.subTest(field=k):
                self.assertNotEqual(first, voice_cache_key(**dict(base, **{k: v})))
        with self.assertRaises(ValueError):
            voice_cache_key(**dict(base, options={"rate": math.nan}))

    def test_review_without_renderer_does_not_prepare(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "review.mp4"
            proc = subprocess.run([sys.executable, "-m", "product_video", "review", str(Path(d) / "project.json"),
                                   str(out), "--prepare-json", '["missing-executable"]'],
                                  capture_output=True, encoding="utf-8")
            self.assertEqual(proc.returncode, 2)
            self.assertIn("renderer command", proc.stderr)
            self.assertFalse(out.exists())
