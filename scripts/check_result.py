"""Check an eval-integrity result and optionally compare it with a calibration key.

Python 3.9+ with no dependencies. Never imports or runs an audited repository.
"""
import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
GAPS = ("ABSENT", "PARTIAL")
SEVERITIES = ("NONE", "HARDENING", "INVALIDATING")
VERDICTS = ("publish_ready", "gradable_with_caveats", "not_publish_ready")

# Gaps whose "Severity if gap" rule in methodology/*.md is INVALIDATING with no
# condition attached. Rules that depend on context stay with the auditor.
ALWAYS_INVALIDATING = {
    "PR1": ("ABSENT",), "CT1": GAPS, "CT6": ("ABSENT",), "HO1": ("ABSENT",), "HO2": ("ABSENT",),
    "HO4": ("ABSENT",), "JV1": ("ABSENT",), "JV2": ("ABSENT",), "RE1": ("ABSENT",),
    "LB1": ("ABSENT",), "LB2": ("ABSENT",), "LB6": ("ABSENT",),
}
# Every benchmark has a run, a corpus, a headline number and an environment.
NEVER_NA = ("PR1", "PR2", "PR3", "PR4", "ST1", "RE1", "RE3")
# These apply as soon as a holdout exists, which CT5 PRESENT asserts.
HOLDOUT_CHECKS = ("HO1", "HO2", "HO3", "HO4", "HO5", "LB2")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object)


def methodology():
    schema = load(ROOT / "schema/result.schema.json")
    dimensions = schema["properties"]["dimensions"]["required"]
    groups = {}
    seen = set()
    for name in dimensions:
        text = (ROOT / "methodology" / f"{name}.md").read_text(encoding="utf-8")
        ids = re.findall(r"^###\s+([A-Z]{2}\d+)\b", text, re.M)
        if not ids or len(set(ids)) != len(ids) or seen.intersection(ids):
            raise ValueError(f"missing or duplicate methodology IDs in {name}")
        groups[name] = ids
        seen.update(ids)
    return groups


def fields(obj, required, optional, where):
    if not isinstance(obj, dict):
        raise ValueError(f"{where}: expected an object")
    missing = set(required) - obj.keys()
    extra = obj.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(f"{where}: missing {sorted(missing)}, unexpected {sorted(extra)}")


def nonempty(value, where):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: expected nonempty text")


def check_item(row, where):
    fields(row, ("id", "status", "severity"), ("evidence", "fix"), where)
    key = row["id"]
    nonempty(key, f"{where}.id")
    status, severity = row["status"], row["severity"]
    if status not in GAPS + ("PRESENT", "N/A"):
        raise ValueError(f"{key}: invalid status")
    allowed = SEVERITIES[1:] if status in GAPS else ("NONE",)
    if severity not in allowed:
        raise ValueError(f"{key}: severity inconsistent with {status}")
    if status in ALWAYS_INVALIDATING.get(key, ()) and severity != "INVALIDATING":
        raise ValueError(f"{key}: {status} is always INVALIDATING under its methodology rule")
    if status == "N/A" and key in NEVER_NA:
        raise ValueError(f"{key}: applies to every benchmark; score it instead of N/A")
    if status in GAPS:
        nonempty(row.get("fix"), f"{key}.fix")
    elif row.get("fix") is not None:
        raise ValueError(f"{key}: fix must be null for {status}")
    evidence = row.get("evidence", [])
    if not isinstance(evidence, list) or not evidence:
        raise ValueError(f"{key}: expected evidence for {status}")
    for source in evidence:
        fields(source, ("file", "note"), ("line",), f"{key}.evidence")
        for field in ("file", "note"):
            nonempty(source[field], f"{key}.evidence.{field}")
        line = source.get("line")
        if line is not None and (type(line) is not int or line < 1):
            raise ValueError(f"{key}: expected a positive evidence line or null")
    return key


def rollup(items):
    statuses = {item["status"] for item in items} - {"N/A"}
    if not statuses:
        return "N/A"
    if len(statuses) == 1:
        return next(iter(statuses))
    return "PARTIAL"


def validate(data, groups):
    fields(data, ("date", "audited_commit", "verdict", "dimensions"), ("repo",), "result")
    nonempty(data["audited_commit"], "audited_commit")
    if "repo" in data:
        nonempty(data["repo"], "repo")
    nonempty(data["date"], "date")
    if date.fromisoformat(data["date"]).isoformat() != data["date"]:
        raise ValueError("expected YYYY-MM-DD")
    fields(data["dimensions"], groups, (), "dimensions")
    checks = {}
    worst = 0
    for name, ids in groups.items():
        dimension = data["dimensions"][name]
        fields(dimension, ("status", "severity", "sub_checks"), (), name)
        rows = dimension["sub_checks"]
        if not isinstance(rows, list):
            raise ValueError(f"{name}: sub_checks must be an array")
        for i, row in enumerate(rows):
            key = check_item(row, f"{name}.sub_checks[{i}]")
            if key not in ids:
                raise ValueError(f"{name}: unexpected sub-check {key}")
            if key in checks:
                raise ValueError(f"{name}: duplicate sub-check {key}")
            checks[key] = (row["status"], row["severity"])
        missing = set(ids) - checks.keys()
        if missing:
            raise ValueError(f"{name}: missing sub-checks {sorted(missing)}")
        status = rollup(rows)
        rank = max(SEVERITIES.index(row["severity"]) for row in rows)
        if (dimension["status"], dimension["severity"]) != (status, SEVERITIES[rank]):
            raise ValueError(f"{name}: expected {status} / {SEVERITIES[rank]}")
        worst = max(worst, rank)
    if checks["CT5"][0] == "PRESENT":
        skipped = [key for key in HOLDOUT_CHECKS if checks[key][0] == "N/A"]
        if skipped:
            raise ValueError(f"CT5 says a holdout exists, so {skipped} cannot be N/A")
    if data["verdict"] != VERDICTS[worst]:
        raise ValueError(f"expected verdict {VERDICTS[worst]}")
    return checks


def verify_evidence(data, root):
    """Check local locators without importing code or displaying its contents."""
    root = root.resolve()
    if not root.is_dir():
        raise ValueError("evidence root must be a directory")
    errors, searches = [], []
    files, lines = {}, 0
    for dimension in data["dimensions"].values():
        for row in dimension["sub_checks"]:
            key = row["id"]
            for item in row["evidence"]:
                name = item["file"]
                line = item.get("line")
                if name.startswith("searched:"):
                    if row["status"] != "PRESENT" and name[9:].strip() and line is None:
                        searches.append(key)
                    else:
                        errors.append(f"{key}: invalid search record")
                    continue
                try:
                    path = (root / name).resolve()
                    if Path(name).is_absolute() or not path.is_relative_to(root):
                        errors.append(f"{key}: evidence must be inside the audited root")
                        continue
                    if not path.is_file():
                        errors.append(f"{key}: missing evidence file {name}")
                        continue
                    if path not in files:
                        with path.open(encoding="utf-8-sig") as stream:
                            files[path] = [bool(text.strip()) for text in stream]
                    if line is None:
                        errors.append(f"{key}: missing line for {name}")
                    elif line > len(files[path]) or not files[path][line - 1]:
                        errors.append(f"{key}: missing or blank line {name}:{line}")
                    else:
                        lines += 1
                except (OSError, ValueError, RuntimeError):
                    errors.append(f"{key}: unreadable evidence {name}")
    return dict(checked_lines=lines, search_records=searches, errors=errors)


def report(data, expected=None):
    groups = methodology()
    checked = validate(data, groups)
    result = {"verdict": data["verdict"], "checks": len(checked)}
    if expected is not None:
        reference = validate(expected, groups)
        mismatches = {key: {"expected": reference[key], "actual": checked[key]}
                      for key in sorted(reference) if reference[key] != checked[key]}
        result.update(expected_verdict=expected["verdict"],
                      matched=len(checked) - len(mismatches), mismatches=mismatches)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("--expect", type=Path, help="compare status and severity by sub-check ID")
    parser.add_argument("--evidence-root", type=Path,
                        help="verify file and line citations against a local checkout")
    parser.add_argument("--expect-commit", metavar="SHA",
                        help="require the audited_commit to match this full Git object ID")
    parser.add_argument("--require-ready", action="store_true", help="also require publish_ready")
    args = parser.parse_args()
    try:
        current = load(args.result)
        if args.expect:
            reference = load(args.expect)
            if not isinstance(reference, dict):
                raise ValueError("expected result must be an object")
        else:
            reference = None
        summary = report(current, reference)
        if args.expect_commit is not None:
            if not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", args.expect_commit):
                raise ValueError("--expect-commit requires a full 40- or 64-digit hexadecimal SHA")
            summary["commit_matches"] = current["audited_commit"].lower() == args.expect_commit.lower()
        if args.evidence_root:
            summary["evidence"] = verify_evidence(current, args.evidence_root)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(summary, indent=2))
    return int(summary.get("commit_matches") is False or
               bool(summary.get("mismatches")) or
               bool(summary.get("evidence", {}).get("errors")) or
               (args.require_ready and summary["verdict"] != "publish_ready"))


if __name__ == "__main__":
    sys.exit(main())
