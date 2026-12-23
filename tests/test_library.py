"""Behavior tests for transferable engineering helpers and the import workflow."""
import importlib.util
import json
import sqlite3
import stat
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from shutil import copyfile


ROOT = Path(__file__).resolve().parents[1]


def module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def tool(skill, script):
    return module(skill.replace("-", "_"), f"skills/{skill}/scripts/{script}.py")


def fixture(skill, name):
    return json.loads((ROOT / "skills" / skill / "assets" / name).read_text(encoding="utf-8"))


evidence = tool("market-evidence-workflow", "check_evidence")
product = tool("product-fact-and-asset", "check_product")
binding = tool("media-artifact-contract", "check_binding")
workflow = tool("role-based-video-workflow", "check_workflow")
jobs = tool("async-analysis-sidecar", "job_queue")
zip_guard = tool("secure-media-ingest", "check_zip")
provenance = tool("git-release-provenance", "verify_package")
backup = tool("health-backup-rollback", "backup_sqlite")
results = tool("regression-evidence-review", "check_results")
importer = module("import_skills", "tools/import_skills.py")
validator = module("validate_library", "tools/validate_library.py")


class EvidenceTests(unittest.TestCase):
    def test_independent_sources_and_direction(self):
        actual = evidence.check(fixture("market-evidence-workflow", "evidence.example.json"))
        self.assertEqual(actual["observations"], 5)
        self.assertEqual(actual["independent_sources"], 4)
        by_market = {record["market"]: record for record in actual["demand_evidence"]}
        self.assertEqual((by_market["US"]["support"], by_market["US"]["oppose"]), (1, 1))
        self.assertEqual(by_market["JP"]["unclear"], 1)
        self.assertEqual(len(actual["duplicate_observations"]), 1)

    def test_unknown_permission_and_fake_real_source(self):
        data = fixture("market-evidence-workflow", "evidence.example.json")
        data["observations"][0]["permission"] = "unknown"
        actual = evidence.check(data)
        self.assertTrue(all(row["support"] == 0 for row in actual["demand_evidence"]))
        data["demo"] = False
        with self.assertRaises(ValueError):
            evidence.check(data)

    def test_bad_relation(self):
        data = fixture("market-evidence-workflow", "evidence.example.json")
        data["relations"][0]["source_id"] = "NONEXISTENT"
        with self.assertRaises(ValueError):
            evidence.check(data)


class ProductTests(unittest.TestCase):
    base = ROOT / "skills/product-fact-and-asset/assets"

    def test_confirmed_facts_and_rights(self):
        report = product.check(fixture("product-fact-and-asset", "product.example.json"), self.base)
        self.assertEqual([row["id"] for row in report["confirmed_facts"]], ["F01"])
        self.assertEqual(report["withheld_assets"], ["A02"])
        self.assertEqual(len(report["usable_assets"][0]["sha256"]), 64)

    def test_changed_hash_rejected(self):
        data = fixture("product-fact-and-asset", "product.example.json")
        data["assets"][0]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            product.check(data, self.base)

    def test_mislabeled_image_rejected(self):
        data = fixture("product-fact-and-asset", "product.example.json")
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "demo_product.png").write_bytes(b"this-is-not-an-image")
            with self.assertRaises(ValueError):
                product.check(data, Path(folder))

    def test_unauthorized_main_and_unknown_source_rejected(self):
        data = fixture("product-fact-and-asset", "product.example.json")
        data["assets"][0]["rights"] = "unknown"
        with self.assertRaises(ValueError):
            product.check(data, self.base)
        data = fixture("product-fact-and-asset", "product.example.json")
        data["facts"][0]["source_ids"] = ["missing"]
        with self.assertRaises(ValueError):
            product.check(data, self.base)


@unittest.skipUnless(importlib.util.find_spec("statsmodels"), "install creative-experiment-analysis requirements")
class ExperimentTests(unittest.TestCase):
    def test_sample_size_and_wilson_interval(self):
        analyze = tool("creative-experiment-analysis", "analyze_ab")
        result = analyze.check(fixture("creative-experiment-analysis", "experiment.example.json"))
        self.assertEqual(result["status"], "continue_sampling")
        self.assertFalse(result["sample_sufficient"])
        self.assertIsNone(result["two_sided_p_value"])
        self.assertGreater(result["required_independent_units_per_arm"], 1000)
        self.assertLess(result["variants"][0]["wilson_interval"][0], .60)
        self.assertGreater(result["variants"][0]["wilson_interval"][1], .60)

    def test_sufficient_design_and_nonrandomized(self):
        analyze = tool("creative-experiment-analysis", "analyze_ab")
        data = fixture("creative-experiment-analysis", "experiment.example.json")
        data["variants"] = [{"id": "A", "successes": 1800, "total": 3000},
                            {"id": "B", "successes": 1950, "total": 3000}]
        result = analyze.check(data)
        self.assertTrue(result["sample_sufficient"])
        self.assertLess(result["two_sided_p_value"], .05)
        data["design"]["randomized"] = False
        self.assertEqual(analyze.check(data)["status"], "descriptive_only")

    def test_invalid_counts_rejected(self):
        analyze = tool("creative-experiment-analysis", "analyze_ab")
        data = fixture("creative-experiment-analysis", "experiment.example.json")
        data["variants"][0]["successes"] = 801
        with self.assertRaises(ValueError):
            analyze.check(data)


class BindingWorkflowTests(unittest.TestCase):
    def test_matching_and_wrong_file(self):
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "fixture.mp4"
            video.write_bytes(b"simulated byte identity")
            report = fixture("media-artifact-contract", "review-binding.example.json")
            report["output_sha256"] = product.sha256_file(video)
            self.assertTrue(binding.check(report, video, "DEMO-POUCH", "demo-creative")["identity_matched"])
            with self.assertRaises(ValueError):
                binding.check(report, video, "OTHER", "demo-creative")
            with self.assertRaises(ValueError):
                binding.check(report, video, "DEMO-POUCH", "OTHER")
            report["status"] = "blocked"
            self.assertFalse(binding.check(report, video, "DEMO-POUCH")["eligible_for_human_review"])
            video.write_bytes(b"different")
            with self.assertRaises(ValueError):
                binding.check(report, video, "DEMO-POUCH")

    def test_legitimate_roles_and_delivery(self):
        data = fixture("role-based-video-workflow", "workflow.example.json")
        result = workflow.check(data)
        self.assertEqual((result["status"], result["version"]), ("delivered", 5))

    def test_stale_role_and_hash_rejected(self):
        initial = fixture("role-based-video-workflow", "workflow.example.json")
        for key, value in [("expected_version", 2), ("role", "creator"), ("output_sha256", "b" * 64)]:
            data = deepcopy(initial)
            data["events"][3][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                workflow.check(data)


class QueueTests(unittest.TestCase):
    def test_owner_and_completion_state(self):
        with tempfile.TemporaryDirectory() as folder:
            queue = jobs.JobQueue(Path(folder) / "queue.sqlite")
            identity = queue.submit("owner-a", "review")
            self.assertIsNone(queue.get("owner-b", identity))
            self.assertEqual(queue.claim()["id"], identity)
            self.assertIsNone(queue.claim())
            queue.finish(identity, result_ref="report-1")
            self.assertEqual(queue.get("owner-a", identity)["state"], "succeeded")
            with self.assertRaises(ValueError):
                queue.finish(identity, result_ref="another")

    def test_limits_and_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            queue = jobs.JobQueue(Path(folder) / "queue.sqlite", max_pending=2, max_per_owner=1)
            first = queue.submit("a", "reference")
            with self.assertRaises(jobs.QueueFull):
                queue.submit("a", "plan")
            second = queue.submit("b", "plan")
            with self.assertRaises(jobs.QueueFull):
                queue.submit("c", "review")
            running = queue.claim()["id"]
            self.assertIn(running, (first, second))
            self.assertEqual(queue.recover_interrupted(), 1)
            self.assertEqual(queue.get("a" if running == first else "b", running)["state"], "failed")
            self.assertNotEqual(queue.claim()["id"], running)

    def test_concurrent_capacity_and_single_claim(self):
        with tempfile.TemporaryDirectory() as folder:
            queue = jobs.JobQueue(Path(folder) / "queue.sqlite", max_pending=4)
            def submit(i):
                try:
                    return queue.submit(f"owner-{i}", "plan")
                except jobs.QueueFull:
                    return None
            with ThreadPoolExecutor(max_workers=8) as pool:
                accepted = [job for job in pool.map(submit, range(8)) if job is not None]
                claims = [job for job in pool.map(lambda _: queue.claim(), range(8)) if job is not None]
            self.assertEqual(len(accepted), 4)
            self.assertEqual(len(claims), 1)


class ZipAndPackageTests(unittest.TestCase):
    def test_valid_zip_and_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "ok.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("media/one.json", "abc")
            self.assertEqual(zip_guard.inspect(archive)["uncompressed_bytes"], 3)
            with self.assertRaises(ValueError):
                zip_guard.inspect(archive, max_total=2)

    def test_traversal_reserved_duplicate_parent(self):
        cases = [["../escape"], ["CON.txt"], ["media\\outside"], ["A.txt", "a.TXT"], ["a", "a/child"],
                 ["a?.txt", "a_.txt"]]
        with tempfile.TemporaryDirectory() as folder:
            for index, names in enumerate(cases):
                archive = Path(folder) / f"bad-{index}.zip"
                with zipfile.ZipFile(archive, "w") as z:
                    for name in names:
                        z.writestr(name.replace("\\", "/"), "fixture")
                # ZipInfo normalizes backslashes during Windows writes. Construct
                # the raw malicious path in both local and central headers.
                if names == ["media\\outside"]:
                    archive.write_bytes(archive.read_bytes().replace(b"media/outside", b"media\\outside"))
                with self.subTest(names=names), self.assertRaises(ValueError):
                    zip_guard.inspect(archive)

    def test_zip_symlink(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "link.zip"
            with zipfile.ZipFile(archive, "w") as z:
                info = zipfile.ZipInfo("link")
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(info, "elsewhere")
            with self.assertRaises(ValueError):
                zip_guard.inspect(archive)

    def test_exact_package_and_drift(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source"
            source.mkdir()
            (source / "SKILL.md").write_bytes(b"fixture")
            archive = Path(folder) / "package.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.write(source / "SKILL.md", "skill/SKILL.md")
            self.assertTrue(provenance.verify(source, archive, "skill/")["identical"])
            (source / "SKILL.md").write_bytes(b"changed")
            (source / "extra").write_bytes(b"another")
            actual = provenance.verify(source, archive, "skill/")
            self.assertEqual(actual["changed"], ["SKILL.md"])
            self.assertEqual(actual["missing"], ["extra"])


class BackupAndAcceptanceTests(unittest.TestCase):
    def test_wal_database_backup_contains_committed_record(self):
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / "source.db"
            snapshot = Path(folder) / "snapshot.db"
            connection = sqlite3.connect(original)
            try:
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("CREATE TABLE items (name TEXT)")
                connection.execute("INSERT INTO items VALUES ('fixture')")
                connection.commit()
                result = backup.backup(original, snapshot)
                self.assertEqual(result["integrity_check"], "ok")
                with closing(sqlite3.connect(snapshot)) as recovered:
                    self.assertEqual(recovered.execute("SELECT name FROM items").fetchone()[0], "fixture")
                with self.assertRaises(ValueError):
                    backup.backup(original, snapshot)
                self.assertEqual(result["sha256"], product.sha256_file(snapshot))
            finally:
                connection.close()

    def test_missing_live_case_prevents_ready(self):
        data = fixture("regression-evidence-review", "results.example.json")
        self.assertFalse(results.check(data)["ready"])
        data["results"][-1].update(status="passed", executed=True, evidence="example-actual-report")
        self.assertTrue(results.check(data)["ready"])
        data["results"][-1]["environment"] = "staging"
        self.assertFalse(results.check(data)["ready"])

    def test_claimed_pass_without_execution_fails(self):
        data = fixture("regression-evidence-review", "results.example.json")
        data["results"][0]["executed"] = False
        self.assertNotIn("plan", results.check(data)["verified_passed"])


class ImportAndCatalogTests(unittest.TestCase):
    def test_catalog_and_same_engine(self):
        self.assertEqual(validator.validate()["skills"], 16)

    def test_dry_run_and_full_import_with_agent(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            messages = importer.install(project, importer.AVAILABLE, dry_run=True, agent=True)
            self.assertEqual(len(messages), 17)
            self.assertFalse((project / ".codeartsdoer").exists())
            messages = importer.install(project, importer.AVAILABLE, agent=True)
            self.assertEqual(sum(message.startswith("INSTALLED ") for message in messages), 16)
            target = project / ".codeartsdoer" / "skills"
            for name in importer.AVAILABLE:
                self.assertEqual((target / name / "SKILL.md").read_bytes(),
                                 (importer.AVAILABLE[name] / "SKILL.md").read_bytes())
            agent = project / ".codeartsdoer" / "agents" / "crossborder-video-dev.md"
            self.assertTrue(agent.is_file())

    def test_selective_import_and_keep_existing(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            importer.install(project, ["secure-media-ingest"], agent=True)
            destination = project / ".codeartsdoer" / "skills" / "secure-media-ingest" / "SKILL.md"
            destination.write_bytes(b"existing customized skill")
            agent = project / ".codeartsdoer" / "agents" / "crossborder-video-dev.md"
            agent.write_bytes(b"existing customized agent")
            messages = importer.install(project, ["secure-media-ingest", "async-analysis-sidecar"], agent=True)
            self.assertEqual(destination.read_bytes(), b"existing customized skill")
            self.assertEqual(agent.read_bytes(), b"existing customized agent")
            self.assertIn("KEEP secure-media-ingest", messages)
            self.assertTrue((project / ".codeartsdoer" / "skills" / "async-analysis-sidecar").exists())


if __name__ == "__main__":
    unittest.main()

