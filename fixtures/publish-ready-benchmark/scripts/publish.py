"""Publish step (synthetic fixture, publish-ready).

Writes every surface the docs promise AND commits it. The public-vs-sequestered
gap table and the same-lab robustness table are produced here, so nothing the
methodology names is left unwired. A guard asserts no publish path is gitignored
before committing (a gitignored path would kill `git add` and ship nothing).
"""

import hashlib
import json
from pathlib import Path
import subprocess

from eval.resume import RESULTS, write_json

# Every path the publish step adds. docs/methodology.md accounts for each of
# these, and each is produced by a pipeline step (aggregate.py / this file).
PUBLISH_PATHS = [
    "data/results/pre_registration.json",  # the run definition, linked by hash from the board
    "data/results/leaderboard.json",     # board + rank bands (aggregate.py)
    "data/results/gap_table.json",       # public-vs-sequestered gap (this file)
    "data/results/same_lab_table.json",  # same-lab robustness (this file)
]


def write_gap_table(public_board, sequestered_board):
    gap = {}
    for model, cell in public_board.items():
        score = sequestered_board.get(model, {}).get("score")
        gap[model] = {"public": cell["score"], "sequestered": score,
                      "gap": None if score is None else cell["score"] - score}
    write_json(RESULTS / "gap_table.json", gap)


def write_same_lab_table(recompute):
    write_json(RESULTS / "same_lab_table.json", recompute)


def assert_no_publish_path_gitignored():
    for path in PUBLISH_PATHS:
        result = subprocess.run(["git", "check-ignore", "--no-index", "--", path],
                                capture_output=True)
        if result.returncode == 0:
            raise SystemExit(f"publish path is gitignored: {path}")
        if result.returncode != 1:
            raise SystemExit(f"could not check ignore rules for {path}")


def snapshot(archive):
    """Bind every surface file to the exact run inputs used locally."""
    files = ["pre_registration.json", "data/public/scenarios.json",
             "data/results/rows.json", str(archive / "checkpoint.json"), *PUBLISH_PATHS]
    return {name: hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in files}


def record_snapshot(archive):
    write_json(archive / "surfaces.json", snapshot(archive))


def commit_publish():
    """Commit the verified surfaces only. No network operations."""
    assert_no_publish_path_gitignored()
    try:
        registration = json.loads(Path("pre_registration.json").read_text())
        receipt = RESULTS / "runs" / registration["run_id"] / "surfaces.json"
        if json.loads(receipt.read_text()) != snapshot(receipt.parent):
            raise SystemExit("inputs or outputs changed since aggregation")
    except (KeyError, OSError, ValueError) as exc:
        raise SystemExit("incomplete publication snapshot") from exc
    staged = subprocess.run(["git", "diff", "--cached", "--quiet", "--", *PUBLISH_PATHS])
    if staged.returncode:
        raise SystemExit("check staged changes to publication files before proceeding")
    subprocess.run(["git", "add", "--", *PUBLISH_PATHS], check=True)
    diff = subprocess.run(["git", "diff", "--cached", "--quiet", "--", *PUBLISH_PATHS])
    if diff.returncode == 0:
        return False
    if diff.returncode != 1:
        raise SystemExit("could not inspect staged publication files")
    subprocess.run(["git", "commit", "--only", "-m", "publish: update leaderboard",
                    "--", *PUBLISH_PATHS], check=True)
    return True
