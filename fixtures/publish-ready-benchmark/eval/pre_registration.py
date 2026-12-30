"""Pre-registration writer (synthetic fixture, publish-ready).

Writes the run definition BEFORE the eval loop. Uses a CANONICAL whole-corpus
sha256 (sorted, serialized set), pins the scoring code, and represents the
sequestered split (this project's name for the holdout) as hash + count only.
"""

import hashlib
import json
import time
from pathlib import Path
from uuid import uuid4

from eval.scoring import JUDGE_PANEL, REPEATS, RUBRIC_CRITERIA, TEMPERATURES
from eval.resume import write_json

SCORING_FILES = ("run.py", "scoring.py", "aggregate.py")


def scoring_rule_hash():
    # The code that turns answers into published numbers. Editing it makes a new run.
    code = b"\0".join((Path(__file__).parent / name).read_bytes() for name in SCORING_FILES)
    return hashlib.sha256(code).hexdigest()


def canonical_corpus_hash(scenarios):
    # Whole-corpus hash: sha256 over the canonically serialized set. Adding,
    # dropping, or editing a scenario changes the digest. Order is normalized.
    blob = json.dumps(sorted(scenarios, key=lambda s: s["id"]), sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()


def sequestered_block(split_dir):
    # The sequestered split (holdout) is recorded as hash + count ONLY.
    # No scenario IDs, no per-scenario index — unlike the public set.
    scenarios = json.loads((Path(split_dir) / "scenarios.json").read_text())
    return {"sha256": canonical_corpus_hash(scenarios), "n_scenarios": len(scenarios)}


def write_pre_registration(models, public_scenarios, split_dir, seed, path):
    prereg = {
        "run_id": f"run-{uuid4().hex}",
        "criteria": RUBRIC_CRITERIA,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "models_under_test": models,
        "corpus_sha256": canonical_corpus_hash(public_scenarios),
        "sequestered_split": sequestered_block(split_dir) if split_dir else None,
        "judge_panel": JUDGE_PANEL,
        "scoring_sha256": scoring_rule_hash(),
        "repeats": REPEATS,
        "seed": seed,
        "temperatures": TEMPERATURES,
        # Append-only correction policy: see docs/methodology.md. Runs are never
        # silently re-run; a correction is a new dated run linked by run_id.
        "correction_policy": "append-only",
    }
    path = Path(path)
    if path.exists():
        previous = json.loads(path.read_text())
        if all(previous.get(k) == v for k, v in prereg.items()
               if k not in {"run_id", "timestamp"}):
            return previous
    history = Path("data/results/runs") / prereg["run_id"]
    history.mkdir(parents=True)
    payload = json.dumps(prereg, indent=2, sort_keys=True)
    (history / "pre_registration.json").write_text(payload)
    write_json(path, prereg)
    return prereg
