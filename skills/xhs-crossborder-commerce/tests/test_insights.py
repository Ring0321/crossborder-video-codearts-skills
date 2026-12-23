import copy
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
RUNTIME = Path(os.environ.get("XHS_ASSISTANT_RUNTIME", str(SKILL.parent / ".runtime")))
sys.path.insert(0, str(SKILL / "scripts"))

from common import InputError
from insights import build_keywords, match_demands, write_keywords, write_matches
from plan import demand_statuses, load_sources


def sample():
    return json.loads((SKILL / "examples" / "demo_insights.json").read_text(encoding="utf-8"))


def temporary_directory():
    runtime = RUNTIME
    runtime.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=runtime, prefix="insights-test-")


def need_for(result, concept):
    return next(n for n in result["needs"] if n["concept"] == concept)


def market_for(need, code):
    return next(m for m in need["markets"] if m["market"] == code)


class KeywordsTests(unittest.TestCase):
    def test_deduplicate_path_and_replay_preserves_previous(self):
        data = sample()
        out = build_keywords(data)
        row = next(e for e in out["entries"] if e["term"] == "通勤收纳包怎么选")
        self.assertEqual(row["intent"], "选购比较")
        self.assertEqual(row["path"], ["通勤收纳包", "通勤收纳包怎么选"])
        self.assertEqual(set(row["source_ids"]), {"INS-K01", "INS-K01-copy", "INS-K04"})
        self.assertEqual(row["independent_locator_count"], 2)
        self.assertEqual(len(row["evidence_occurrences"]), 2)
        self.assertEqual(row["observed_dates"], ["2026-11-03", "2026-11-11"])
        self.assertEqual(build_keywords(data, previous=out), out)

    def test_append_history_resolves_existing_parent_and_preserves_seed_suggestion(self):
        items = sample()["keywords"]
        initial = build_keywords({"version": 1, "demo": True, "keywords": [items[0]]})
        self_suggestion = {**items[0], "id": "INS-K09", "term": items[0]["root"], "rank": 3}
        delta = {"version": 1, "demo": True, "keywords": [items[2], items[4], self_suggestion]}
        updated = build_keywords(delta, previous=initial)
        row = next(e for e in updated["entries"] if e["term"] == items[0]["term"])
        self.assertEqual(row["id"], initial["entries"][0]["id"])
        self.assertEqual(row["first_observed_on"], "2026-11-03")
        self.assertEqual(row["last_observed_on"], "2026-11-11")
        self.assertEqual(len(updated["entries"]), 3)
        self.assertEqual(build_keywords(delta, previous=updated), updated)

    def test_screenshot_hash_replayed_and_changed_evidence_rejected(self):
        data = sample()
        data["keywords"][0]["evidence"]["screenshot"] = "evidence.bin"
        with temporary_directory() as temp:
            base_dir = Path(temp)
            proof = base_dir / "evidence.bin"
            proof.write_bytes(b"test evidence")
            verified = build_keywords(data, base_dir=base_dir)
            evidence = next(row["evidence"] for row in verified["source_records"] if row["id"] == "INS-K01")
            self.assertEqual(len(evidence["screenshot_sha256"]), 64)
            self.assertEqual(build_keywords(data, previous=verified), verified)
            proof.write_bytes(b"changed evidence")
            with self.assertRaises(InputError):
                build_keywords(data, previous=verified, base_dir=base_dir)

    def test_parent_links_validate_and_same_term_market_separation(self):
        data = sample()
        result = build_keywords(data)
        child = next(e for e in result["entries"] if e["term"] == "通勤收纳包怎么选 拉链")
        self.assertEqual(child["path"], ["通勤收纳包", "通勤收纳包怎么选", "通勤收纳包怎么选 拉链"])
        self.assertEqual({e["market"] for e in result["entries"] if e["term"] == "commuter pouch price"}, {"US", "GB"})
        data["keywords"][2]["parent"] = "nonexistent"
        with self.assertRaises(InputError):
            build_keywords(data)

    def test_source_conflict_and_demo_separation(self):
        data = sample()
        previous = build_keywords(data)
        data["keywords"][0]["rank"] = 99
        with self.assertRaises(InputError):
            build_keywords(data, previous=previous)
        data = sample()
        data["demo"] = False
        with self.assertRaises(InputError):
            build_keywords(data)

    def test_unknown_permission_and_unsupplied_rank_remain_explicit(self):
        out = build_keywords(sample())
        row = next(e for e in out["entries"] if e["term"] == "通勤收纳包售后")
        self.assertEqual(row["eligible_source_ids"], [])
        source = next(s for s in out["source_records"] if s["id"] == "INS-K04")
        self.assertIsNone(source["rank"])
        self.assertNotIn("search_volume", row)

    def test_keywords_exports_and_existing_history_replay(self):
        result = build_keywords(sample())
        with temporary_directory() as temp:
            output = Path(temp)
            write_keywords(output, result)
            for name in ("keyword-library.json", "关键词库.csv", "关键词库.md"):
                self.assertTrue((output / name).is_file())
            self.assertEqual(build_keywords(sample(), previous=json.loads((output / "keyword-library.json").read_text(encoding="utf-8"))), result)


class DemandTests(unittest.TestCase):
    def test_concepts_match_without_inventing_similarity_or_support(self):
        result = match_demands(sample(), engine="concepts")
        self.assertEqual(result["engine"]["name"], "explicit_concepts")
        need = need_for(result, "commute_small_items")
        self.assertEqual(set(need["anchor_ids"]), {"INS-X01", "INS-X01-copy", "INS-X02"})
        us = market_for(need, "US")
        japan = market_for(need, "JP")
        self.assertTrue(all(m["similarity"] is None for m in us["matches"]))
        match = next(m for m in japan["matches"] if m["source_id"] == "INS-JP01")
        self.assertTrue(match["candidate"])
        self.assertEqual(match["stance"], "unclear")
        self.assertEqual(market_for(need, "DE")["candidate_count"], 0)

    def test_confirmed_support_and_counterevidence_survive_plan_market_filter(self):
        result = match_demands(sample(), engine="concepts")
        evidence = result["case_evidence"]
        target_id = need_for(result, "commute_small_items")["id"]
        needs_by_market = {}
        for market in ("US", "JP"):
            loaded = load_sources(copy.deepcopy(evidence["sources"]), True)
            needs_by_market[market] = demand_statuses(copy.deepcopy(evidence["needs"]), loaded, {"market": market, "direction": "export"})[target_id]
        us = needs_by_market["US"]
        self.assertEqual(us["status"], "conflict")
        self.assertEqual(us["independent_support_count"], 1)
        self.assertEqual(us["opposes"], ["INS-US02"])
        self.assertEqual(needs_by_market["JP"]["status"], "unverified")
        zip_need = need_for(result, "zipper_smooth")
        pending = next(m for m in market_for(zip_need, "US")["matches"] if m["source_id"] == "INS-US04")
        self.assertEqual(pending["stance"], "unclear")
        self.assertIn("INS-US01-copy", [s["id"] for s in evidence["sources"]])

    def test_relation_requires_existing_eligible_source_and_explicit_confirmation(self):
        data = sample()
        data["relations"].append({"anchor_id": "INS-X01", "source_id": "INS-DE01", "stance": "support", "confirmed": True})
        with self.assertRaises(InputError):
            match_demands(data, engine="concepts")
        data = sample()
        data["relations"].append({"anchor_id": "INS-X01", "source_id": "INS-US01", "stance": "oppose", "confirmed": True})
        result = match_demands(data, engine="concepts")
        row = next(m for m in market_for(need_for(result, "commute_small_items"), "US")["matches"] if m["source_id"] == "INS-US01")
        self.assertTrue(row["relation_conflict"])
        self.assertEqual(row["stance"], "oppose")
        self.assertEqual({r["stance"] for r in row["relations"]}, {"support", "oppose"})

    def test_auto_without_cached_model_uses_explicit_concepts(self):
        with temporary_directory() as temp:
            result = match_demands(sample(), model_cache=Path(temp), engine="auto")
            self.assertEqual(result["engine"]["name"], "explicit_concepts")
            self.assertTrue(result["engine"]["fallback_reason"])
            with self.assertRaises(InputError):
                match_demands(sample(), model_cache=Path(temp) / "missing", engine="embedding")

    def test_exports_and_stable_needs(self):
        result = match_demands(sample(), engine="concepts")
        flipped = sample()
        flipped["observations"].reverse()
        self.assertEqual([n["id"] for n in result["needs"]], [n["id"] for n in match_demands(flipped, engine="concepts")["needs"]])
        with temporary_directory() as temp:
            output = Path(temp)
            write_matches(output, result)
            for name in ("demand-matches.json", "demand-matches.csv", "跨语种需求匹配.md", "case-evidence.json"):
                self.assertTrue((output / name).is_file())
            self.assertEqual(json.loads((output / "case-evidence.json").read_text(encoding="utf-8")), result["case_evidence"])

    def test_real_multilingual_embedding_from_local_cache(self):
        cache = RUNTIME / "models" / "fastembed"
        if importlib.util.find_spec("fastembed") is None or not list(cache.rglob("model_optimized.onnx")):
            self.skipTest("需本地准备 FastEmbed 多语种模型，方可独立运行该集成测试")
        result = match_demands(sample(), model_cache=cache, engine="embedding")
        self.assertEqual(result["engine"]["name"], "fastembed")
        self.assertEqual(result["engine"]["dimensions"], 384)
        need = need_for(result, "commute_small_items")
        us = market_for(need, "US")
        similarity = {m["source_id"]: m["similarity"] for m in us["matches"]}
        self.assertGreater(similarity["INS-US01"], similarity["INS-US03"])
        self.assertGreater(similarity["INS-US01"], 0.55)
        japan = next(m for m in market_for(need, "JP")["matches"] if m["source_id"] == "INS-JP01")
        self.assertGreater(japan["similarity"], 0.55)
        self.assertEqual(japan["stance"], "unclear")


if __name__ == "__main__":
    unittest.main()
