import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from product_video.cli import CHECKS, Invalid, affected, check_video, digest, load, release

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("product_fixture", ROOT / "examples/product-video/make_example.py")
FIXTURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIXTURE)

class ProductWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        FIXTURE.create(self.root)
        self.path = self.root / "project.json"
        self.p = load(self.path, check_assets=True)

    def put(self, p):
        self.path.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
        return self.path

    def reject(self, p, error):
        with self.assertRaisesRegex(Invalid, error):
            load(self.put(p))

    def test_working_public_entry(self):
        r = subprocess.run([sys.executable, "-m", "product_video", "validate", str(self.path), "--check-assets"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["total_frames"], 300)

    def test_picture_change_limits_rerender(self):
        q = copy.deepcopy(self.p)
        q["assets"]["image-a"]["sha256"] = "b" * 64
        actual = affected(self.p, load(self.put(q)))
        self.assertEqual(actual["rerender_shots"], ["a"])
        self.assertEqual(actual["review_or_replace_voice_segments"], [])
        self.assertFalse(actual["timeline_changed"])

    def test_hang_fix_preserves_video_and_caption(self):
        q = copy.deepcopy(self.p)
        q["narration"]["a"]["pronunciation"] = {"一行一行": "yì háng yì háng"}
        q["assets"]["voice-a"]["sha256"] = "b" * 64
        actual = affected(self.p, load(self.put(q)))
        self.assertTrue(actual["voice_only_candidate"])
        self.assertFalse(actual["captions_changed"])
        self.assertEqual(actual["rerender_shots"], [])
        self.assertEqual(actual["review_or_replace_voice_segments"], ["a"])

    def test_captions_change_rerenders_affected_shot(self):
        q = copy.deepcopy(self.p)
        q["narration"]["a"]["captions"][0]["end_frame"] -= 3
        actual = affected(self.p, load(self.put(q)))
        self.assertEqual(actual["rerender_shots"], ["a"])
        self.assertTrue(actual["captions_changed"])
        self.assertFalse(actual["voice_only_candidate"])

    def test_moved_shot_start_invalidates_timeline(self):
        q = copy.deepcopy(self.p)
        q["shots"][0]["end_frame"] += 2
        q["shots"][1]["start_frame"] += 2
        actual = affected(self.p, load(self.put(q)))
        self.assertEqual(actual["rerender_shots"], ["a", "b"])
        self.assertTrue(actual["timeline_changed"])

    def test_wrong_caption_rejected(self):
        self.p["narration"]["a"]["captions"][0]["text"] = "一杭一杭看。"
        self.reject(self.p, "preserve script")

    def test_synthetic_image_cannot_prove_claim(self):
        self.p["shots"][0]["proof_visuals"] = ["image-a"]
        self.reject(self.p, "proof visuals")

    def test_disallowed_or_unapproved_claim_rejected(self):
        self.p["claims"]["demo"]["approved"] = False
        self.reject(self.p, "claim not approved")

    def test_short_shot_rejected(self):
        self.p["shots"][0]["end_frame"] = 40
        self.reject(self.p, "minimum hold")

    def test_escape_and_tamper_rejected(self):
        self.p["assets"]["image-a"]["path"] = "../parent.ppm"
        self.reject(self.p, "Unsafe path")
        self.p["assets"]["image-a"]["path"] = "image-a.ppm"
        (self.root / "image-a.ppm").write_bytes(b"tampered")
        with self.assertRaisesRegex(Invalid, "asset bytes differ"):
            load(self.put(self.p), check_assets=True)

    def test_invalid_schema_and_bool_times(self):
        q = copy.deepcopy(self.p)
        q["schema_version"] = True
        self.reject(q, "Unsupported schema")
        self.p["shots"][0]["start_frame"] = False
        self.reject(self.p, "must be an integer")

    def test_global_style_is_rejected_not_ignored(self):
        self.p["style"] = "frosted"
        self.reject(self.p, "top-level field")

    def test_caption_keeps_latin_word_spacing(self):
        self.p["narration"]["a"]["text"] = "Use AI U now."
        self.p["narration"]["a"]["captions"][0]["text"] = "Use AIU now."
        self.reject(self.p, "preserve script")

    def test_fps_change_requires_review_of_all_narration(self):
        q = copy.deepcopy(self.p)
        q["canvas"]["fps"] = 25
        result = affected(self.p, load(self.put(q)))
        self.assertTrue(result["timeline_changed"])
        self.assertEqual(result["review_or_replace_voice_segments"], ["a", "b"])

    def test_impact_cli_rejects_changed_file_with_stale_hash(self):
        alternate = self.root / "after.json"
        alternate.write_bytes(self.path.read_bytes())
        (self.root / "image-a.ppm").write_bytes(b"changed")
        r = subprocess.run([sys.executable, "-m", "product_video", "impact", str(self.path), str(alternate)],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("asset bytes differ", r.stderr)

    def test_duplicate_json_key_rejected(self):
        self.path.write_text('{"schema_version":1,"schema_version":2}', encoding="utf-8")
        with self.assertRaisesRegex(Invalid, "Duplicate JSON key"):
            load(self.path)

    def test_release_requires_bound_file_and_manifest_and_confirmed_rights(self):
        tech = {"file_sha256": "a" * 64, "technical_metadata_pass": True}
        ph = digest(self.path)
        review = dict(file_sha256=tech["file_sha256"], project_sha256=ph)
        for key in CHECKS:
            review[key] = {"pass": True, "evidence": "human fixture"}
        with self.assertRaisesRegex(Invalid, "rights"):
            release(self.p, tech, review, ph)
        for v in self.p["assets"].values():
            v.update(rights="confirmed", rights_evidence="synthetic fixture")
        with self.assertRaisesRegex(Invalid, "manifest"):
            release(self.p, tech, review, "0" * 64)
        self.assertTrue(release(self.p, tech, review, ph)["release_checklist_pass"])
        review["pronunciation"]["pass"] = False
        with self.assertRaisesRegex(Invalid, "pronunciation"):
            release(self.p, tech, review, ph)

    def test_export_probe_metadata_and_wrong_rate(self):
        target = self.root / "test.mp4"
        target.write_bytes(b"synthetic probe response, not actual video")
        def data(fps):
            return json.dumps({"streams": [
                {"codec_type": "video", "width": 108, "height": 192, "avg_frame_rate": fps,
                 "r_frame_rate": fps, "nb_frames": "300", "duration": "10.0"},
                {"codec_type": "audio", "duration": "10.0"}]})
        with patch("product_video.cli.subprocess.run", return_value=subprocess.CompletedProcess([],0, data("30/1"))):
            self.assertEqual(check_video(self.p, target, "ffprobe")["file_sha256"], digest(target))
        with patch("product_video.cli.subprocess.run", return_value=subprocess.CompletedProcess([],0, data("25/1"))):
            with self.assertRaisesRegex(Invalid, "frame rate"):
                check_video(self.p, target, "ffprobe")

if __name__ == "__main__":
    unittest.main()