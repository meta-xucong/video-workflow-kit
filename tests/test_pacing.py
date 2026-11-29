import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from product_video.pacing import compile_pacing, verify_caption_carry


class PacingTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        self.path = self.root / "project.json"
        style = self.root / "approved.css"
        style.write_bytes(b".caption{font-size:48px}")
        self.rules = {
            "caption_style": {"path": style.name, "sha256": hashlib.sha256(style.read_bytes()).hexdigest()},
            "opening": {"shot": "open", "visible_frames": 90},
            "focus": {"body": [{"card": 0, "caption": 0, "phrase": "Watch the graph"},
                               {"card": 1, "caption": 1, "phrase": "Check the report"}]},
            "motion": {"open": [{"frame": 0, "phase": 0}, {"frame": 89, "phase": 89}]},
        }
        self.project = {
            "canvas": {"fps": 30},
            "shots": [{"id":"open","start_frame":0,"end_frame":90,"visuals":["title"]},
                      {"id":"body","start_frame":90,"end_frame":230,"visuals":["report"]}],
            "narration": {"n": {"captions": [{"start_frame":90,"text":"Watch the graph, then think."},
                                            {"start_frame":155,"text":"Check the report."}]}},
        }

    def compile(self):
        (self.root / "pacing.json").write_text(json.dumps(self.rules), encoding="utf-8")
        return compile_pacing(self.path, self.project)

    def test_compiles_visible_hold_and_stable_focus(self):
        x = self.compile()
        self.assertEqual(x["opening_visible_frames"], 90)
        self.assertEqual(x["focus"]["1"], [{"card":0,"start":90,"end":155},{"card":1,"start":155,"end":230}])

    def test_first_frame_flash_is_not_a_valid_opening(self):
        self.rules["opening"]["visible_frames"] = 38
        with self.assertRaisesRegex(ValueError, "Opening subject"):
            self.compile()

    def test_mid_cue_words_do_not_trigger_earlier_highlight(self):
        self.rules["focus"]["body"][0]["phrase"] = "then think"
        with self.assertRaisesRegex(ValueError, "phrase is not at cue start"):
            self.compile()

    def test_fast_focus_swap(self):
        self.project["narration"]["n"]["captions"][1]["start_frame"] = 100
        with self.assertRaisesRegex(ValueError, "focus needs"):
            self.compile()

    def test_motion_reversal(self):
        self.rules["motion"]["open"].insert(1, {"frame":20,"phase":30})
        self.rules["motion"]["open"].insert(2, {"frame":21,"phase":21})
        with self.assertRaisesRegex(ValueError, "motion clock reverses"):
            self.compile()

    def test_motion_jump(self):
        self.rules["motion"]["open"].insert(1, {"frame":1,"phase":10})
        with self.assertRaisesRegex(ValueError, "motion clock jumps too fast"):
            self.compile()

    def test_caption_style_change_fails(self):
        (self.root / "approved.css").write_bytes(b".caption{font-size:30px}")
        with self.assertRaisesRegex(ValueError, "caption style changed"):
            self.compile()

    def test_cut_must_keep_untouched_subtitled_scene(self):
        cut = {"cuts": [{"asset":x["visuals"][0],"mode":"clip","source_in_frame":0} for x in self.project["shots"]]}
        verify_caption_carry(cut, self.project)
        bad = copy.deepcopy(cut)
        bad["cuts"][1]["source_in_frame"] = 1
        with self.assertRaisesRegex(ValueError,"do not trim or substitute"):
            verify_caption_carry(bad, self.project)


if __name__ == "__main__":
    unittest.main()
