import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from product_video.edge_narration import PRESET, cue_bounds, render


def word(text, offset, duration=1000000):
    return dict(text=text, offset=offset, duration=duration)


class EdgeNarrationTest(unittest.TestCase):
    def test_cues_follow_words_but_keep_caption_text(self):
        cues = [("显示文本，", "替代，"), ("再看。", "再看。")]
        self.assertEqual(cue_bounds(cues, [word("替代", 1000000), word("再看", 4000000)], 1),
                         [(0.1, 0.4), (0.4, 0.5)])

    def test_rejects_split_and_missing_words(self):
        for words in ([word("测试", 1000000)], [word("测", 1000000)]):
            with self.assertRaises(ValueError):
                cue_bounds([("测", "测"), ("试", "试")], words, 1)
        with self.assertRaises(ValueError):
            cue_bounds([("测", "测")], [word("测", 15000000)], 1)

    def test_cold_requires_consent_then_reuses_actual_settings(self):
        with tempfile.TemporaryDirectory() as root, patch(
            "product_video.edge_narration.decode", return_value=b"\0\1" * 24000
        ):
            root = Path(root)
            plan, cache = root / "plan.json", root / "cache"
            config = dict(preset=PRESET, segments=[dict(cues=[dict(text="字幕。", spoken_text="测试。")])])
            calls = []

            async def fake(text, voice, rate, pitch):
                calls.append((text, voice, rate, pitch))
                return b"fixture", [word("测试", 3000000)]

            def build(output, allowed):
                plan.write_text(json.dumps(config), encoding="utf-8")
                return render(plan, root / output, cache, "unused", allowed, synth=fake, provider_version="fixture")

            with self.assertRaisesRegex(ValueError, "allow-online"):
                build("cold", False)
            self.assertFalse(calls)
            self.assertFalse((root / "cold").exists())
            self.assertEqual(build("cold", True), 1)
            self.assertEqual(calls, [("测试。", "zh-CN-XiaoxiaoNeural", 10, 2)])
            config["segments"][0]["cues"][0]["text"] = "修改字幕。"
            self.assertEqual(build("warm", False), 1)
            self.assertEqual(len(calls), 1)
            row, = json.loads((root / "warm" / "timings.json").read_text(encoding="utf-8"))
            self.assertEqual(row, dict(id=1, text="修改字幕。", t0=.55, t1=.65))
            config["segments"][0]["pitch_hz"] = 4
            with self.assertRaisesRegex(ValueError, "allow-online"):
                build("changed", False)
            self.assertEqual(len(calls), 1)
            with self.assertRaises(FileExistsError):
                build("warm", True)
