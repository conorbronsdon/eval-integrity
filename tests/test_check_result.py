"""Calibration tests use the public synthetic fixtures and no model calls."""
import ast
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import check_result as check
from scripts.prepare_fixture import prepare


ROOT = Path(__file__).resolve().parents[1]
KEYS = sorted(ROOT.glob("fixtures/*/expected-result.json"))


class ResultTests(unittest.TestCase):
    def setUp(self):
        self.actual = check.load(KEYS[0])
        self.expected = deepcopy(self.actual)

    def test_keys_and_sub_check_order(self):
        for path in KEYS:
            key = check.load(path)
            result = deepcopy(key)
            for dim in result["dimensions"].values():
                dim["sub_checks"].reverse()
            result["date"] = "2026-12-01"
            self.assertEqual(check.report(result, key)["matched"], 37)

    def test_same_verdict_can_hide_misclassification(self):
        for row in self.actual["dimensions"]["judge-validity"]["sub_checks"]:
            if row["id"] == "JV4":
                row["status"] = "ABSENT"
                changed = row["id"]
                break
        result = check.report(self.actual, self.expected)
        self.assertEqual(list(result["mismatches"]), [changed])
        self.assertEqual(result["matched"], 36)

    def test_coverage_and_rollup_errors(self):
        for mutation in ("duplicate", "missing", "unexpected", "severity", "dimension",
                         "verdict", "date", "line", "missing-evidence",
                         "present-without-evidence", "missing-fix"):
            with self.subTest(mutation=mutation):
                data = deepcopy(self.actual)
                dim = data["dimensions"]["pre-registration"]
                items = dim["sub_checks"]
                if mutation == "duplicate":
                    items.append(items[0])
                elif mutation == "missing":
                    items.pop()
                elif mutation == "unexpected":
                    items[0]["id"] = "ST3"
                elif mutation == "severity":
                    items[0]["severity"] = "INVALIDATING"
                elif mutation == "dimension":
                    dim["status"] = "ABSENT"
                elif mutation == "verdict":
                    data["verdict"] = "publish_ready"
                elif mutation == "date":
                    data["date"] = "2026-02-31"
                elif mutation == "line":
                    items[0]["evidence"][0]["line"] = True
                elif mutation == "missing-evidence":
                    items[1]["evidence"] = []
                elif mutation == "present-without-evidence":
                    self.assertEqual(items[0]["status"], "PRESENT")
                    items[0]["evidence"] = []
                else:
                    items[1]["fix"] = " "
                with self.assertRaises(ValueError):
                    check.report(data)

    def test_all_keys_have_locators_in_original_and_export(self):
        for path in KEYS:
            with self.subTest(fixture=path.parent.name), tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / "benchmark"
                prepare(path.parent, target)
                data = check.load(path)
                original = check.verify_evidence(data, path.parent)
                exported = check.verify_evidence(data, target)
                self.assertEqual(original["errors"], [])
                self.assertEqual(original, exported)
                self.assertGreater(original["checked_lines"], 0)
                for dim in data["dimensions"].values():
                    for row in dim["sub_checks"]:
                        for source in row["evidence"]:
                            if source["line"] is None:
                                continue
                            name = source["file"]
                            line = source["line"] - 1
                            actual = (target / name).read_text().splitlines()[line].strip()
                            before = (path.parent / name).read_text().splitlines()[line].strip()
                            self.assertTrue(before.startswith(actual), (row["id"], before, actual))

    def test_evidence_errors_reported_by_id_without_source_text(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "example").write_text("private note\n\n")
            try:
                (root / "outside").symlink_to(KEYS[0])
                symlinks = True
            except OSError:  # e.g. Windows without symlink privilege
                symlinks = False
            for name, number in [("example", 2), ("example", 3), ("example", None),
                                 ("missing", 1), ("outside", 1), ("../file", 1),
                                 ("searched: examples", None), (str(KEYS[0]), 1)]:
                with self.subTest(name=name, line=number):
                    if name == "outside" and not symlinks:
                        self.skipTest("cannot create symlinks on this system")
                    data = deepcopy(self.actual)
                    row = data["dimensions"]["pre-registration"]["sub_checks"][0]
                    row["evidence"] = [dict(file=name, note="claimed", line=number)]
                    findings = check.verify_evidence(data, root)["errors"]
                    self.assertTrue(any(f.startswith("PR1:") for f in findings))
                    self.assertNotIn("private note", str(findings))

    def test_ready_requires_evidence(self):
        key = next(p for p in KEYS if p.parent.name == "publish-ready-benchmark")
        data = check.load(key)
        data["dimensions"]["pre-registration"]["sub_checks"][0]["evidence"] = []
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "result.json"
            path.write_text(json.dumps(data))
            for args in ([], ["--require-ready"], ["--evidence-root", key.parent]):
                run = subprocess.run([sys.executable, ROOT / "scripts/check_result.py", path, *args],
                                     text=True, capture_output=True)
                self.assertEqual(run.returncode, 2, run.stdout)
                self.assertIn("PR1", run.stderr)

    def test_all_inapplicable_is_not_ready(self):
        data = deepcopy(self.actual)
        for dim in data["dimensions"].values():
            dim.update(status="N/A", severity="NONE")
            for row in dim["sub_checks"]:
                row.update(status="N/A", severity="NONE", fix=None)
        data["verdict"] = "publish_ready"
        with self.assertRaisesRegex(ValueError, "PR1: applies to every"):
            check.report(data)

    def rescore(self, data):
        """Recompute roll-ups and the verdict, as a self-consistent audit would."""
        worst = 0
        for dim in data["dimensions"].values():
            rank = max(check.SEVERITIES.index(row["severity"]) for row in dim["sub_checks"])
            dim.update(status=check.rollup(dim["sub_checks"]), severity=check.SEVERITIES[rank])
            worst = max(worst, rank)
        data["verdict"] = check.VERDICTS[worst]

    def test_invalidating_gaps_cannot_be_downgraded(self):
        weak = check.load(ROOT / "fixtures/weak-benchmark/expected-result.json")
        ready = check.load(ROOT / "fixtures/publish-ready-benchmark/expected-result.json")
        for data in (weak, ready):
            for dim in data["dimensions"].values():
                for row in dim["sub_checks"]:
                    if row["severity"] == "INVALIDATING":
                        row["severity"] = "HARDENING"
        self.rescore(weak)
        self.assertEqual(weak["verdict"], "gradable_with_caveats")
        with self.assertRaisesRegex(ValueError, "always INVALIDATING"):
            check.report(weak)
        for key, statuses in check.ALWAYS_INVALIDATING.items():
            for status in statuses:
                with self.subTest(key=key, status=status):
                    data = deepcopy(ready)
                    row = next(r for d in data["dimensions"].values()
                               for r in d["sub_checks"] if r["id"] == key)
                    row.update(status=status, severity="HARDENING", fix="fix it")
                    self.rescore(data)
                    with self.assertRaisesRegex(ValueError, f"{key}: .*always INVALIDATING"):
                        check.report(data)
                    row["severity"] = "INVALIDATING"
                    self.rescore(data)
                    self.assertEqual(check.report(data)["verdict"], "not_publish_ready")

    def test_na_cannot_hide_checks_that_apply(self):
        ready = check.load(ROOT / "fixtures/publish-ready-benchmark/expected-result.json")
        for key in check.NEVER_NA + check.HOLDOUT_CHECKS:
            with self.subTest(key=key):
                data = deepcopy(ready)
                row = next(r for d in data["dimensions"].values()
                           for r in d["sub_checks"] if r["id"] == key)
                row.update(status="N/A", severity="NONE")
                self.rescore(data)
                with self.assertRaisesRegex(ValueError, key):
                    check.report(data)

    def test_release_gate_is_bound_to_full_audited_revision(self):
        key = ROOT / "fixtures/publish-ready-benchmark/expected-result.json"
        data = check.load(key)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "result.json"

            def gate(recorded, expected):
                data["audited_commit"] = recorded
                path.write_text(json.dumps(data))
                return subprocess.run([sys.executable, ROOT / "scripts/check_result.py", path,
                                       "--expect-commit", expected, "--require-ready",
                                       "--evidence-root", key.parent], capture_output=True, text=True)

            for length in (40, 64):
                sha = "ab" * (length // 2)
                result = gate(sha, sha.upper())
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(json.loads(result.stdout)["commit_matches"])
                for recorded in ("uncommitted", "FIXTURE", sha[:10], sha[:-1] + "c"):
                    result = gate(recorded, sha)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertFalse(json.loads(result.stdout)["commit_matches"])
            for bad in ("HEAD", "", "a" * 41, "x" * 40):
                self.assertEqual(gate(bad, bad).returncode, 2)

    def test_cli(self):
        def run(path, *extra):
            return subprocess.run([sys.executable, ROOT / "scripts/check_result.py",
                                   path, *extra], capture_output=True, text=True)

        self.assertEqual(run(KEYS[0]).returncode, 0)
        self.assertEqual(run(KEYS[0], "--require-ready").returncode, 1)
        mismatch = run(KEYS[0], "--expect", KEYS[-1])
        self.assertEqual(mismatch.returncode, 1)
        self.assertTrue(json.loads(mismatch.stdout)["mismatches"])
        with tempfile.TemporaryDirectory() as folder:
            invalid = Path(folder) / "result.json"
            invalid.write_text('{"date": "a", "date": "b"}')
            self.assertEqual(run(invalid).returncode, 2)
            self.assertIn("duplicate JSON key", run(invalid).stderr)


class PreparationTests(unittest.TestCase):
    def test_exports_preserve_code_without_key_or_verdict(self):
        for key in KEYS:
            with self.subTest(fixture=key.parent.name), tempfile.TemporaryDirectory() as folder:
                out = Path(folder) / "project"
                prepare(key.parent, out)
                self.assertTrue((out / "README.md").is_file())
                self.assertFalse((out / "expected-result.json").exists())
                with self.assertRaises(FileExistsError):
                    prepare(key.parent, out)
                for path in out.rglob("*"):
                    if not path.is_file():
                        continue
                    text = path.read_text(encoding="utf-8")
                    for hint in ("publish-ready", "deliberately *mixed*", "built to pass all",
                                 "Deliberately weak", "concept-search auditor"):
                        self.assertNotIn(hint, text)
                    if path.suffix == ".py":
                        original = key.parent / path.relative_to(out)
                        tree = ast.parse(original.read_text(encoding="utf-8"))
                        if ast.get_docstring(tree) is not None:
                            tree.body.pop(0)
                        self.assertEqual(ast.dump(tree), ast.dump(ast.parse(text)))
