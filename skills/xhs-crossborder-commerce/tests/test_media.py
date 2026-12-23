"""Actual local-media integration and validation regressions for the v4 skill."""

import copy
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
EXAMPLES = SKILL / "examples"
RUNTIME = Path(os.environ.get("XHS_ASSISTANT_RUNTIME", str(SKILL.parent / ".runtime")))
WHISPER = RUNTIME / "models" / "whisper-tiny"
sys.path.insert(0, str(SKILL / "scripts"))

from common import InputError
from media import analyze_references, check_format, check_watchlist, review_videos
from plan import prepare
from reports import write_plan


def load_demo():
    return json.loads((EXAMPLES / "demo_media.json").read_text(encoding="utf-8"), parse_float=Decimal)


def write_demo_plan(out):
    case = json.loads((EXAMPLES / "demo_case.json").read_text(encoding="utf-8"), parse_float=Decimal)
    plan = prepare(case, EXAMPLES)
    out.mkdir()
    write_plan(out, plan)
    # Exercise the real persisted summary, not mutably shared input dicts.
    return json.loads((out / "summary.json").read_text(encoding="utf-8"), parse_float=Decimal)


class MediaValidationTests(unittest.TestCase):
    def test_reference_requires_explicit_authorization(self):
        fixture = load_demo()
        fixture["references"][0]["permission"] = "public_reference"
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(InputError):
                analyze_references(fixture, EXAMPLES, Path(temporary), WHISPER)

    def test_reference_rejects_url_and_future_date(self):
        fixture = load_demo()
        fixture["references"][0]["observed_on"] = "2999-01-01"
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(InputError):
                analyze_references(fixture, EXAMPLES, Path(temporary), WHISPER)
            fixture = load_demo()
            fixture["references"][0]["file"] = "https://example.com/reference.mp4"
            with self.assertRaises(InputError):
                analyze_references(fixture, EXAMPLES, Path(temporary), WHISPER)

    def test_review_watchlist_must_link_to_unconfirmed_fact(self):
        fixture = load_demo()
        fixture["reviews"][0]["watchlist"][0]["fact_id"] = "F01"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan = write_demo_plan(root / "plan")
            with self.assertRaises(InputError):
                review_videos(fixture, EXAMPLES, plan, root / "plan", root / "out", WHISPER)

    def test_review_rejects_source_asset_hash_changed(self):
        fixture = load_demo()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan = write_demo_plan(root / "plan")
            asset = root / "plan" / "video-studio" / "materials" / "A01.png"
            asset.write_bytes(b"different")
            with self.assertRaises(InputError):
                review_videos(fixture, EXAMPLES, plan, root / "plan", root / "out", WHISPER)

    def test_split_phrase_in_recognized_evidence_is_flagged(self):
        first_box = [[0.1, 0.8], [0.3, 0.8], [0.3, 0.9], [0.1, 0.9]]
        second_box = [[0.35, 0.8], [0.8, 0.8], [0.8, 0.9], [0.35, 0.9]]
        frames = [{"time": 3, "image": "frame.jpg", "ocr": [
            {"text": "100%", "confidence": 0.95, "box": first_box},
            {"text": "Waterproof", "confidence": 0.9, "box": second_box}]}]
        transcript = {"segments": [{"start": 2.5, "end": 3, "text": "100 percent"},
                                   {"start": 3.1, "end": 3.5, "text": "waterproof"}]}
        watch = [{"fact_id": "F04", "phrases": ["100% waterproof", "100 percent waterproof"]}]
        issues = check_watchlist(frames, transcript, watch)
        self.assertEqual({i["evidence"]["channel"] for i in issues}, {"asr", "ocr"})
        self.assertTrue(all(i["severity"] == "blocking" for i in issues))

    def test_invalid_interval_is_rejected_before_loading_model(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(InputError):
                analyze_references(load_demo(), EXAMPLES, Path(temporary), WHISPER, sample_interval=0)

    def test_video_resolution_uses_website_rendering_tier(self):
        variant = {"duration": 15, "ratio": "9:16"}
        metadata = {"container": "mov,mp4,m4a,3gp,3g2,mj2", "major_brand": "isom", "duration": 15,
                    "width": 540, "height": 960, "display_aspect_ratio": 9 / 16}
        record = {"file": "sample.mp4", "target_resolution": "768P"}
        self.assertIn("format_resolution", {issue["code"] for issue in check_format(record, metadata, variant)})
        self.assertEqual(check_format(dict(record, target_resolution="480P"), metadata, variant), [])
        metadata.update(width=720, height=1280)
        self.assertEqual(check_format(record, metadata, variant), [])
        self.assertIn("format_resolution", {issue["code"] for issue in check_format(dict(record, target_resolution="2K"), metadata, variant)})


MEDIA_READY = (all(importlib.util.find_spec(name) is not None for name in
                   ("scenedetect", "cv2", "rapidocr_onnxruntime", "faster_whisper"))
               and shutil.which("ffmpeg") and shutil.which("ffprobe")
               and (WHISPER / "model.bin").is_file())


@unittest.skipUnless(MEDIA_READY, "真实媒体测试需要增强运行环境、FFmpeg 和本地 Whisper 模型")
class RealMediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.data = load_demo()
        cls.plan_dir = cls.root / "plan"
        cls.plan = write_demo_plan(cls.plan_dir)
        cls.reference_dir = cls.root / "reference"
        cls.review_dir = cls.root / "review"
        cls.references = analyze_references(cls.data, EXAMPLES, cls.reference_dir, WHISPER)
        cls.reviews = review_videos(cls.data, EXAMPLES, cls.plan, cls.plan_dir, cls.review_dir, WHISPER)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_real_reference_cuts_frames_and_asr_ocr(self):
        self.assertEqual(len(self.references["references"]), 2)
        record = self.references["references"][0]
        self.assertEqual(record["metadata"]["width"] * 16, record["metadata"]["height"] * 9)
        self.assertAlmostEqual(record["metadata"]["duration"], 15, places=1)
        self.assertTrue(any(abs(cut - 4.5) < 0.25 for cut in record["cuts"]))
        self.assertTrue(any(abs(cut - 11.3) < 0.25 for cut in record["cuts"]))
        self.assertTrue(record["transcript"]["segments"])
        self.assertTrue(any(frame["ocr"] for frame in record["frames"]))
        self.assertTrue(all((self.reference_dir / frame["image"]).is_file() for frame in record["frames"]))
        for segment in record["transcript"]["segments"]:
            self.assertLess(segment["start"], segment["end"])

    def test_reference_brief_has_structural_evidence_only(self):
        brief = json.loads((self.reference_dir / "reference-brief.json").read_text(encoding="utf-8"))
        profile = brief["profiles"][0]
        self.assertEqual(profile["observed_reference_count"], 2)
        self.assertEqual(len(profile["source_ids"]), 2)
        self.assertNotIn("100% Waterproof", json.dumps(brief, ensure_ascii=False))
        self.assertNotIn("Loose essentials everywhere?", json.dumps(brief, ensure_ascii=False))
        self.assertGreaterEqual(profile["median_shot_count"], 2)
        self.assertTrue((self.reference_dir / "参考视频结构分析.md").is_file())

    def test_good_review_never_auto_approves(self):
        review = self.reviews["reviews"][0]
        self.assertEqual(review["status"], "human_review")
        self.assertTrue(review["voice_checks"])
        self.assertTrue(review["overlay_checks"])
        self.assertTrue(all(item["status"] == "observed_candidate" for item in review["voice_checks"]))
        self.assertTrue(all(item["status"] == "observed_candidate" for item in review["overlay_checks"]))
        self.assertTrue(any(frame["status"] == "similar_candidate" for frame in review["product_match"]["samples"]))
        self.assertFalse(any(issue["severity"] == "blocking" for issue in review["issues"]))

    def test_bad_review_blocks_actual_transcribed_and_recognized_claim(self):
        review = self.reviews["reviews"][1]
        self.assertEqual(review["status"], "blocked")
        violations = [i for i in review["issues"] if i["code"] == "unconfirmed_claim"]
        self.assertTrue(violations)
        self.assertTrue(all(i["fact_id"] == "F04" for i in violations))
        self.assertTrue(any(i["evidence"]["channel"] == "ocr" for i in violations))
        self.assertTrue(any(i["evidence"]["channel"] == "asr" for i in violations))
        self.assertTrue(any(i["code"] == "safe_area" for i in review["issues"]))
        self.assertTrue(any(i["code"] == "format_resolution" for i in review["issues"]))
        self.assertTrue(any(item["status"] == "needs_review" for item in review["product_match"]["samples"]))
        self.assertTrue(all(i["time"]["start"] >= 0 for i in violations))

    def test_bridge_binds_exact_mp4_hash_and_variant(self):
        paths = sorted(self.review_dir.glob("*_studio-review.json"))
        self.assertEqual(len(paths), 2)
        actual = {hashlib.sha256(p.read_bytes()).hexdigest() for p in
                  (EXAMPLES / "demo_good.mp4", EXAMPLES / "demo_bad.mp4")}
        for path in paths:
            review = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(review["kind"], "xhs-crossborder-review")
            self.assertEqual(review["version"], 1)
            self.assertEqual(review["variant_id"], "V01")
            self.assertEqual(review["sku"], "DEMO-POUCH-01")
            if self.plan["variants"][0].get("creative_id"):
                self.assertEqual(review["creative_id"], self.plan["variants"][0]["creative_id"])
            self.assertIn(review["output_sha256"], actual)
            self.assertTrue(review["note"])
            self.assertLessEqual(len(review["note"].encode("utf-16-le")) // 2, 800)

    def test_actual_wrong_ratio_and_duration_are_blocked(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            wrong = root / "wrong.mp4"
            result = subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-y", "-f", "lavfi",
                                     "-i", "color=c=red:s=160x160:r=10:d=2", "-an", "-c:v", "libx264",
                                     "-pix_fmt", "yuv420p", str(wrong)], capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0)
            data = copy.deepcopy(self.data)
            data["reviews"] = [dict(data["reviews"][0], file=str(wrong))]
            review = review_videos(data, EXAMPLES, self.plan, self.plan_dir, root / "out", WHISPER)["reviews"][0]
            self.assertEqual(review["status"], "blocked")
            self.assertTrue({"format_ratio", "format_duration"}.issubset({i["code"] for i in review["issues"]}))

    def test_corrupt_mp4_is_blocked_and_missing_watchlist_is_exposed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            corrupt = root / "corrupt.mp4"
            corrupt.write_bytes(b"corrupt local mp4 fixture")
            data = copy.deepcopy(self.data)
            data["reviews"] = [dict(data["reviews"][0], file=str(corrupt), watchlist=[])]
            review = review_videos(data, EXAMPLES, self.plan, self.plan_dir, root / "out", WHISPER)["reviews"][0]
            self.assertEqual(review["status"], "blocked")
            self.assertEqual(review["output_sha256"], hashlib.sha256(corrupt.read_bytes()).hexdigest())
            self.assertTrue({"format_invalid", "watchlist_incomplete"}.issubset({i["code"] for i in review["issues"]}))


if __name__ == "__main__":
    unittest.main()
