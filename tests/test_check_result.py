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
            self.assertEqual(check.report(result, key)["matched"], 36)

    def test_same_verdict_can_hide_misclassification(self):
        for row in self.actual["dimensions"]["judge-validity"]["sub_checks"]:
            if row["status"] == "PARTIAL":
                row["status"] = "ABSENT"
                changed = row["id"]
                break
        result = check.report(self.actual, self.expected)
        self.assertEqual(list(result["mismatches"]), [changed])
        self.assertEqual(result["matched"], 35)

    def test_coverage_and_rollup_errors(self):
        for mutation in ("duplicate", "missing", "unexpected", "severity", "dimension",
                         "verdict", "date", "line", "missing-evidence", "missing-fix"):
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
                else:
                    items[1]["fix"] = " "
                with self.assertRaises(ValueError):
                    check.report(data)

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
