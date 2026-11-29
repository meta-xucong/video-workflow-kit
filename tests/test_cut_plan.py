import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from product_video.cut_plan import BRIEF, PLAN, verify
from product_video.render_cut import ass_time


class CutPlanTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        self.manifest = self.root / "project.json"
        self.project = {"canvas": {"fps": 30},
                        "assets": {"short": {"path": "short.mp4"}, "long": {"path": "long.mp4"}},
                        "narration": {"n": {"captions": [{"start_frame": 6}]}},
                        "shots": [{"id": "shot", "start_frame": 5, "end_frame": 22,
                                   "visuals": ["short", "long"]}]}
        self.rule = {"candidates": [{"asset": s, "mode": "clip", "source_in_frame": 2}
                                    for s in ("short", "long")],
                     "required_cue": {"narration": "n", "caption_index": 0, "max_offset_frames": 1}}
        probe = patch("product_video.cut_plan.probe",
                           side_effect=lambda p, *_: 19 if p.stem == "long" else 18)
        self.probe = probe.start()
        self.addCleanup(probe.stop)

    def save(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")

    def make(self):
        self.save(BRIEF, {"shots": {"shot": self.rule}})
        return verify(self.manifest, self.project, make=True)

    def test_subtitle_centisecond_never_falls_after_its_frame(self):
        self.assertEqual(ass_time(125, 30), "0:00:04.16")
        self.assertEqual(ass_time(126, 30), "0:00:04.20")

    def test_short_candidate_falls_through_exact_source_end_is_legal(self):
        plan = self.make()
        self.assertEqual(plan["cuts"][0]["asset"], "long")
        self.assertEqual(plan["cuts"][0]["source_out_frame"], 19)
        self.save(PLAN, plan)
        self.assertEqual(verify(self.manifest, self.project), plan)

    def test_source_exhaustion_no_implicit_freeze(self):
        self.rule["candidates"].pop()
        with self.assertRaisesRegex(ValueError, "source range exceeds"):
            self.make()

    def test_late_picture_fails_without_probing(self):
        self.project["narration"]["n"]["captions"][0]["start_frame"] = 20
        with self.assertRaisesRegex(ValueError, "misses required cue"):
            self.make()
        self.probe.assert_not_called()

    def test_matched_timeline_cannot_change_source_range(self):
        plan = self.make()
        plan["cuts"][0]["source_in_frame"] += 1
        self.save(PLAN, plan)
        with self.assertRaisesRegex(ValueError, "differs from allowed"):
            verify(self.manifest, self.project)

    def test_bool_is_not_a_frame_number(self):
        self.project["shots"][0]["start_frame"] = 1
        self.project["shots"][0]["end_frame"] = 10
        self.rule.pop("required_cue")
        plan = self.make()
        plan["cuts"][0]["start_frame"] = True
        self.save(PLAN, plan)
        with self.assertRaisesRegex(ValueError, "must be an integer"):
            verify(self.manifest, self.project)


if __name__ == "__main__":
    unittest.main()
