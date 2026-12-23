import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))

from common import InputError
from experiments import build_iteration, write_iteration
from metrics import feedback_metrics
from plan import merge_case_evidence, merge_reference_brief, prepare
from reports import write_plan


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.examples = SKILL / "examples"
        self.raw = json.loads((self.examples / "demo_case.json").read_text(encoding="utf-8"), parse_float=Decimal)

    def test_stable_creative_id_changes_with_creative(self):
        a = prepare(copy.deepcopy(self.raw), self.examples)
        b = prepare(copy.deepcopy(self.raw), self.examples)
        first = a["variants"][0]["creative_id"]
        self.assertEqual(len(first), 64)
        self.assertEqual(first, b["variants"][0]["creative_id"])
        self.raw["variants"][0]["shots"][0]["voice"] = "Where are your small essentials?"
        c = prepare(self.raw, self.examples)
        self.assertNotEqual(first, c["variants"][0]["creative_id"])

    def test_native_studio_handoff_and_batch_csv(self):
        plan = prepare(copy.deepcopy(self.raw), self.examples)
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            write_plan(output, plan)
            path = output / "video-studio" / "V01_studio-handoff.json"
            bundle = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(bundle["kind"], "xhs-crossborder-studio")
            self.assertEqual(bundle["creative_id"], plan["variants"][0]["creative_id"])
            self.assertIn(bundle["creative_id"], bundle["brief"]["need"])
            self.assertEqual(bundle["brief"]["duration"], 15)
            self.assertEqual(bundle["workflow"]["version"], 1)
            self.assertTrue((path.parent / bundle["materials"][0]["file"]).is_file())
            self.assertTrue((path.parent / "V01_商品导入.csv").is_file())
            self.assertFalse((path.parent / "V04_studio-handoff.json").exists())

    def test_merge_market_evidence_uses_native_need_and_is_idempotent(self):
        patch = {"version": 1, "demo": True,
                 "sources": [{"id": "INS-X01", "kind": "red_note", "platform": "小红书", "market": "CN",
                              "observed_on": "2026-11-10", "locator": "demo://keyword/packing", "permission": "owned", "summary": "模拟整理小物需求"},
                             {"id": "INS-US01", "kind": "market_review", "platform": "模拟美国评论", "market": "US",
                              "observed_on": "2026-11-10", "locator": "demo://local/packing", "permission": "owned", "summary": "小物整理的匹配候选"}],
                 "needs": [{"id": "INS-NEED01", "insight": "通勤小物整理", "red_sources": ["INS-X01"],
                            "search_terms": ["commute organizer"], "market_evidence": [{"source_id": "INS-US01", "stance": "unclear"}]}]}
        raw = merge_case_evidence(copy.deepcopy(self.raw), patch)
        repeated = merge_case_evidence(raw, patch)
        self.assertEqual(len(repeated["sources"]), len(raw["sources"]))
        repeated["variants"][0]["need_id"] = "INS-NEED01"
        result = prepare(repeated, self.examples)
        self.assertEqual(result["variants"][0]["status"], "exploratory")
        self.assertEqual(result["variants"][0]["need_id"], "INS-NEED01")
        patch["demo"] = False
        with self.assertRaises(InputError):
            merge_case_evidence(copy.deepcopy(self.raw), patch)

    def test_reference_profile_cross_market_is_excluded(self):
        brief = {"version": 1, "kind": "xhs-crossborder-reference-brief", "demo": True,
                 "profiles": [{"market": "US", "locale": "en-US", "source_ids": ["REF1"], "reference_ids": ["VID1"],
                               "observed_reference_count": 1, "median_duration": 15, "median_shot_count": 3,
                               "median_first_shot_seconds": 4.5, "median_shot_seconds": 5,
                               "opening_hook_candidate_count": 1, "closing_cta_candidate_count": 1, "observations": []},
                              {"market": "JP", "locale": "ja-JP", "source_ids": ["REF2"], "reference_ids": ["VID2"],
                               "observed_reference_count": 1, "median_duration": 15, "median_shot_count": 3,
                               "median_first_shot_seconds": 3, "median_shot_seconds": 5,
                               "opening_hook_candidate_count": 1, "closing_cta_candidate_count": 0, "observations": []}], "limits": []}
        result = prepare(merge_reference_brief(copy.deepcopy(self.raw), brief), self.examples)
        variant = result["variants"][0]
        self.assertEqual([p["reference_ids"] for p in variant["reference_patterns"]], [["VID1"]])
        self.assertIn("VID1", variant["handoff"]["research"])
        self.assertNotIn("VID2", variant["handoff"]["research"])


class IterationTests(unittest.TestCase):
    def setUp(self):
        self.examples = SKILL / "examples"
        raw = json.loads((self.examples / "demo_case.json").read_text(encoding="utf-8"), parse_float=Decimal)
        self.plan = prepare(raw, self.examples)
        self.feedback = feedback_metrics(self.examples / "demo_feedback.csv")

    def test_observational_feedback_links_creative_and_replays_idempotently(self):
        result = build_iteration(self.plan, self.feedback)
        self.assertEqual(result["tests"][0]["inference_status"], "observational")
        self.assertEqual(len(result["library"]["records"]), 3)
        self.assertEqual(result["library"]["records"][0]["creative_id"], self.plan["variants"][0]["creative_id"])
        again = build_iteration(self.plan, self.feedback, previous=result["library"])
        self.assertEqual(len(again["library"]["records"]), 3)

    def test_simulated_plan_rejects_actual_feedback(self):
        self.feedback["rows"][0]["sample_type"] = "actual"
        with self.assertRaises(InputError):
            build_iteration(self.plan, self.feedback)

    def test_randomized_design_uses_sample_adequacy_and_intervals(self):
        design = {"version": 1, "demo": True, "tests": [{"test_id": "TEST-HOOK", "design": "randomized",
                   "randomization_confirmed": True, "independent_units_confirmed": True, "metric": "hold_3s_pct",
                   "alpha": "0.05", "power": "0.8", "baseline_rate": "0.60", "target_rate": "0.65"}]}
        result = build_iteration(self.plan, self.feedback, design=design)
        trial = result["tests"][0]
        self.assertIn(trial["inference_status"], ("insufficient_sample", "stats_runtime_missing"))
        if trial["inference_status"] == "insufficient_sample":
            self.assertGreater(trial["required_n_per_arm"], 850)
            self.assertEqual(len(trial["intervals"]), 2)
            self.assertEqual(trial["statistics_engine"], "statsmodels")

    @unittest.skipUnless(importlib.util.find_spec("statsmodels"), "需要实际 statsmodels 环境")
    def test_randomized_sufficient_sample_and_unconfirmed_design(self):
        design = {"version": 1, "demo": True, "tests": [{"test_id": "TEST-HOOK", "design": "randomized",
                   "randomization_confirmed": True, "independent_units_confirmed": True, "metric": "hold_3s_pct",
                   "alpha": "0.05", "power": "0.8", "baseline_rate": "0.60", "target_rate": "0.65"}]}
        for row, successes, rate in zip(self.feedback["rows"][:2], (1800, 2100), ("60.00", "70.00")):
            row["raw_counts"].update(video_starts="3000", views_3s=str(successes))
            row["metrics"]["hold_3s_pct"] = rate
        result = build_iteration(self.plan, self.feedback, design=design)
        trial = result["tests"][0]
        self.assertEqual(trial["inference_status"], "supported_candidate")
        self.assertEqual(trial["statistics_engine"], "statsmodels")
        self.assertLess(trial["p_value"], 0.05)
        self.assertEqual(trial["statistical_candidate_variant_id"], "V02")
        self.assertEqual(result["next_tests"][0]["candidate_variant_id"], "V02")
        design["tests"][0]["independent_units_confirmed"] = False
        unconfirmed = build_iteration(self.plan, self.feedback, design=design)
        self.assertEqual(unconfirmed["tests"][0]["inference_status"], "design_unconfirmed")
        self.assertNotIn("candidate_variant_id", unconfirmed["next_tests"][0])

    def test_blocked_exact_output_review_is_linked(self):
        row = self.feedback["rows"][0]
        row["output_sha256"] = "a" * 64
        review = {"version": 1, "demo": True, "reviews": [{"id": "BAD", "variant_id": "V01",
                  "creative_id": self.plan["variants"][0]["creative_id"], "sku": self.plan["product"]["sku"],
                  "output_sha256": row["output_sha256"], "status": "blocked", "issues": [{"code": "unsupported_claim"}]}]}
        result = build_iteration(self.plan, self.feedback, reviews=review)
        record = result["library"]["records"][0]
        self.assertEqual(record["review_status"], "blocked")
        self.assertTrue(all(t.get("candidate_variant_id") != "V01" for t in result["next_tests"]))

    def test_different_hash_cannot_inherit_review(self):
        row = self.feedback["rows"][0]
        row["output_sha256"] = "b" * 64
        review = {"version": 1, "demo": True, "reviews": [{"id": "OTHER", "variant_id": "V01",
                  "creative_id": self.plan["variants"][0]["creative_id"], "sku": self.plan["product"]["sku"],
                  "output_sha256": "a" * 64, "status": "human_review"}]}
        result = build_iteration(self.plan, self.feedback, reviews=review)
        record = result["library"]["records"][0]
        self.assertEqual(record["review_status"], "output_unlinked")
        self.assertEqual(record["review_ids"], [])

    def test_library_conflicting_observation_does_not_silently_replace(self):
        first = build_iteration(self.plan, self.feedback)
        self.feedback["rows"][0]["raw_counts"]["impressions"] = "999999"
        with self.assertRaises(InputError):
            build_iteration(self.plan, self.feedback, previous=first["library"])

    def test_iteration_writes_independent_deliverables(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            write_iteration(out, build_iteration(self.plan, self.feedback))
            for name in ("creative-library.json", "experiment_summary.json", "next_test.json", "创意试验与运营迭代.md"):
                self.assertTrue((out / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
