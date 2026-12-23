import csv
import json
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))

from common import InputError
from metrics import feedback_metrics, unit_economics
from plan import image_dimensions, prepare
from reports import write_feedback, write_plan
from studio import default_timeline


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.examples = SKILL / "examples"
        self.data = json.loads((self.examples / "demo_case.json").read_text(encoding="utf-8"), parse_float=Decimal)

    def result(self):
        return prepare(self.data, self.examples)

    def test_demo_expected_statuses_and_economics(self):
        result = self.result()
        self.assertEqual([v["status"] for v in result["variants"]], ["pending_review", "pending_review", "exploratory", "blocked"])
        self.assertEqual([n["status"] for n in result["needs"]], ["supported", "conflict", "unverified"])
        self.assertEqual(result["needs"][0]["independent_support_count"], 2)
        self.assertEqual(result["unit_economics"]["contribution_before_ads"], "7.80")
        self.assertEqual(result["unit_economics"]["contribution_after_ads"], "4.80")
        self.assertIn("已核对", result["test_designs"][0]["status"])

    def test_other_market_does_not_count(self):
        self.data["sources"][4]["market"] = "GB"
        result = self.result()
        need = result["needs"][0]
        self.assertEqual(need["independent_support_count"], 1)
        self.assertIn("M02", need["excluded"])
        self.assertEqual(result["variants"][0]["status"], "exploratory")

    def test_duplicate_locator_is_not_independent(self):
        self.data["sources"][4]["locator"] = self.data["sources"][3]["locator"]
        self.assertEqual(self.result()["needs"][0]["status"], "preliminary")

    def test_counter_evidence_remains_visible(self):
        self.data["needs"][0]["market_evidence"].append({"source_id": "M03", "stance": "oppose"})
        need = self.result()["needs"][0]
        self.assertEqual(need["status"], "conflict")
        self.assertEqual(need["opposes"], ["M03"])

    def test_market_opinion_cannot_confirm_product_fact(self):
        self.data["product"]["facts"][1]["source_ids"] = ["X01", "M01"]
        result = self.result()
        self.assertFalse(result["product"]["facts"][1]["supported"])
        self.assertEqual(result["variants"][0]["status"], "blocked")
        self.assertNotIn("handoff", result["variants"][0])

    def test_unconfirmed_claim_and_reference_asset_not_handed_off(self):
        blocked = self.result()["variants"][3]
        self.assertEqual(blocked["status"], "blocked")
        self.assertTrue(any("F04" in issue for issue in blocked["issues"]))
        self.assertTrue(any("A03" in issue for issue in blocked["issues"]))

    def test_missing_or_unlicensed_main_image_blocks(self):
        self.data["product"]["assets"][0]["file"] = "now-missing.png"
        result = self.result()
        self.assertEqual(result["variants"][0]["status"], "blocked")
        self.assertTrue(any("主图" in msg for msg in result["variants"][0]["issues"]))

    def test_image_header_checks_and_demo_marker(self):
        self.assertEqual(image_dimensions((self.examples / "demo_main.png").read_bytes()), (1200, 900, "png"))
        self.assertIn("模拟案例", self.result()["variants"][0]["handoff"]["need"])
        with tempfile.TemporaryDirectory() as temporary:
            fake = Path(temporary) / "pretend.png"
            fake.write_text("not an image", encoding="utf-8")
            self.data["product"]["assets"][0]["file"] = str(fake)
            result = self.result()
            self.assertEqual(result["variants"][0]["status"], "blocked")
            self.assertTrue(any("图片头格式" in issue for issue in result["product"]["assets"][0]["issues"]))

    def test_next_actions_use_target_language_candidates(self):
        result = self.result()
        self.assertTrue(any("desk essentials pouch" in action and "US" in action for action in result["next_actions"]))

    def test_site_default_timing(self):
        self.assertEqual(default_timeline(15), [(Decimal("0.0"), Decimal("4.5")), (Decimal("4.5"), Decimal("11.3")), (Decimal("11.3"), Decimal("15.0"))])
        self.data["variants"][0]["shots"][0]["end"] = 3
        self.data["variants"][0]["shots"][1]["start"] = 3
        variant = self.result()["variants"][0]
        self.assertEqual(variant["status"], "blocked")
        self.assertTrue(any("默认策划交接镜头" in issue for issue in variant["issues"]))

    def test_channel_duration_and_market(self):
        self.data["variants"][2]["duration"] = 5
        result = self.result()
        self.assertEqual(result["variants"][2]["status"], "blocked")
        self.assertEqual(result["variants"][0]["handoff"]["ratio"], "9:16")

    def test_reels_planner_fields(self):
        self.data["variants"][0]["channel"] = "instagram_reels_ads"
        variant = self.result()["variants"][0]
        self.assertEqual(variant["handoff"]["platform"], "Instagram Reels Ads")
        self.assertEqual(variant["handoff"]["ratio"], "9:16")

    def test_import_xhs_uses_chinese_market(self):
        self.data["campaign"].update(direction="import_to_xhs", market="CN")
        self.data["variants"] = self.data["variants"][:1]
        self.data["variants"][0].update(channel="xiaohongshu_video_note", locale="zh-CN")
        self.data["needs"][0]["market_evidence"] = [{"source_id": "X01", "stance": "support"}]
        result = self.result()
        self.assertEqual(result["variants"][0]["handoff"]["platform"], "小红书视频笔记")
        self.assertEqual(result["needs"][0]["independent_support_count"], 1)

    def test_demo_locator_not_allowed_as_actual(self):
        self.data["demo"] = False
        with self.assertRaises(InputError):
            self.result()

    def test_missing_economics_keeps_unknown_values(self):
        result = unit_economics({"currency": "USD", "sale_price": "20.00", "product_cost": "2.00"})
        self.assertIn("freight", result["missing"])
        self.assertNotIn("contribution_after_ads", result)
        with self.assertRaises(InputError):
            unit_economics({"currency": "USD", "sale_price": "20.00", "discount": "21.00"})

    def test_negative_margin_has_no_feasible_break_even_cpa(self):
        self.data["unit_economics"]["product_cost"] = "30.00"
        result = self.result()
        self.assertTrue(result["unit_economics"]["contribution_before_ads"].startswith("-"))
        self.assertIsNone(result["unit_economics"]["break_even_cpa"])
        self.assertTrue(any("广告前单品贡献为负" in action for action in result["next_actions"]))

    def test_nonpaired_test_is_not_reported_controlled(self):
        self.data["variants"][1]["shots"][1]["voice"] = "Different middle copy."
        design = self.result()["test_designs"][0]
        self.assertEqual(design["status"], "待调整版本与单变量设置")

    def test_note_requires_known_commercial_relation(self):
        self.data["note"]["relationship"] = "unknown"
        self.assertIn("商业关系待确认", self.result()["note"]["issues"])

    def test_outputs_are_real_fields_and_blocked_not_exported(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary)
            write_plan(out, self.result())
            workflow = json.loads((out / "video-studio" / "video-studio-workflow.json").read_text(encoding="utf-8"))
            self.assertEqual(workflow["version"], 1)
            self.assertFalse(workflow["optimize"])
            self.assertTrue((out / "video-studio" / "V01_策划交接.txt").is_file())
            self.assertTrue((out / "video-studio" / "V03_字段.json").is_file())
            self.assertFalse((out / "video-studio" / "V04_字段.json").exists())
            self.assertTrue((out / "小红书笔记草稿.md").is_file())
            self.assertEqual((out / "video-studio" / "materials" / "A01.png").read_bytes(), (self.examples / "demo_main.png").read_bytes())
            self.assertTrue((out / "video-studio" / "materials" / "A02.png").is_file())
            self.assertFalse((out / "video-studio" / "materials" / "A03.png").exists())
            summary = (out / "summary.json").read_text(encoding="utf-8")
            self.assertNotIn("_source_path", summary)

    def test_cli_existing_target_is_preserved(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "existing"
            target.mkdir()
            marker = target / "important.txt"
            marker.write_text("keep", encoding="utf-8")
            run = subprocess.run([sys.executable, "-B", str(SKILL / "scripts" / "run.py"), "plan", "--demo", "--output", str(target)], capture_output=True)
            self.assertEqual(run.returncode, 2)
            self.assertEqual(marker.read_text(encoding="utf-8"), "keep")


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.path = SKILL / "examples" / "demo_feedback.csv"

    def editing(self, path, change):
        with self.path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            rows = list(reader)
            names = reader.fieldnames
        change(rows)
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=names)
            writer.writeheader()
            writer.writerows(rows)

    def test_numeric_results_and_empty_denominators(self):
        result = feedback_metrics(self.path)
        self.assertEqual(result["rows"][0]["metrics"]["hold_3s_pct"], "60.00")
        self.assertEqual(result["rows"][1]["metrics"]["hold_3s_pct"], "64.71")
        self.assertIsNone(result["rows"][2]["metrics"]["ctr_pct"])
        self.assertEqual(result["comparisons"][0]["observed_best"], ["V02"])

    def test_actual_and_simulated_separated(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "feedback.csv"
            self.editing(path, lambda rows: rows[1].update(sample_type="actual"))
            result = feedback_metrics(path)
            self.assertEqual(len(result["comparisons"]), 3)
            self.assertTrue(all("observed_best" not in group for group in result["comparisons"]))

    def test_bad_count_and_reversed_date_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "feedback.csv"
            self.editing(path, lambda rows: rows[0].update(views_3s="900"))
            with self.assertRaises(InputError):
                feedback_metrics(path)
            self.editing(path, lambda rows: rows[0].update(end_date="2026-10-01"))
            with self.assertRaises(InputError):
                feedback_metrics(path)

    def test_csv_formula_labels_do_not_execute_as_formulas(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "feedback.csv"
            self.editing(path, lambda rows: rows[0].update(audience="=1+1"))
            write_feedback(root, feedback_metrics(path))
            with (root / "运营指标.csv").open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(next(csv.DictReader(stream))["audience"], "'=1+1")


if __name__ == "__main__":
    unittest.main()
