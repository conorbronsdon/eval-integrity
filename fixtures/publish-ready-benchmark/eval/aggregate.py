"""Aggregation + gated publish (synthetic fixture, publish-ready).

Scenario-level bootstrap CIs (fixed seed), rank bands over overlapping CIs, a
pass^k reliability metric with documented semantics, and a single exclusion
entry point that drops the null agent, the sequestered split, and non-default
configs. A completeness gate blocks a partial board.
"""

import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean

from eval.pre_registration import canonical_corpus_hash, scoring_rule_hash
from eval.resume import RESULTS, write_json
from eval.run import NULL_AGENT
from eval.scoring import (REPEATS, SUCCESS_THRESHOLD, krippendorff_alpha, length_bias_slope,
                          same_lab_recompute)
from scripts.publish import record_snapshot, write_gap_table, write_same_lab_table

NULL_AGENT_CEILING = 0.1
BOOTSTRAP_SEED = 1234
BOOTSTRAP_B = 2000
EXPECTED_MODELS = {"rival-planner", "rival-mini", "acme-tool-1"}


def exclude_non_contestants(rows):
    # Single exclusion entry point: null agent, sequestered-split rows, and any
    # non-default config are all dropped before the public aggregate.
    return [
        r for r in rows
        if r["model"] != NULL_AGENT
        and not r.get("is_sequestered", False)
        and r.get("config", "default") == "default"
    ]


def bootstrap_ci(scenario_scores, seed=BOOTSTRAP_SEED, b=BOOTSTRAP_B):
    rng = random.Random(seed)                       # fixed seed
    ids = sorted(scenario_scores)
    means = []
    for _ in range(b):
        draw = [scenario_scores[rng.choice(ids)] for _ in ids]  # resample SCENARIOS
        means.append(sum(draw) / len(draw))
    means.sort()
    return means[int(0.025 * b)], means[int(0.975 * b)]


def pass_hat_k(attempts_by_scenario):
    # pass^k = share of scenarios where ALL k independent attempts succeed
    # (documented in docs/methodology.md; distinct from pass@k = at-least-one).
    return mean(all(score >= SUCCESS_THRESHOLD for score in attempts)
                for attempts in attempts_by_scenario.values())


def rank_bands(board):
    # Cluster models whose CIs overlap into the same band (multiple-comparison
    # guard): a strict 1-2-3 order is not published when CIs overlap.
    # Sweep intervals so a wide CI can bridge two narrower ones. Looking
    # only at adjacent scores can put overlapping intervals in different bands.
    bands = []
    low = None
    for name in sorted(board, key=lambda m: (-board[m]["ci_high"], m)):
        cell = board[name]
        if low is None or cell["ci_high"] < low:
            bands.append([])
            low = cell["ci_low"]
        low = min(low, cell["ci_low"])
        bands[-1].append(name)
    return [sorted(band, key=lambda m: (-board[m]["score"], m)) for band in bands]


def aggregate(rows):
    by_model = defaultdict(lambda: defaultdict(list))
    for row in exclude_non_contestants(rows):
        by_model[row["model"]][row["scenario_id"]].append(row["score"])
    board = {}
    for model, samples in by_model.items():
        # Give each scenario one vote regardless of repeat count.
        scen = {key: mean(values) for key, values in samples.items()}
        low, high = bootstrap_ci(scen)
        board[model] = {
            "score": mean(scen.values()),
            "ci_low": low,
            "ci_high": high,
            f"pass_hat_{REPEATS}": pass_hat_k(samples),
        }
    return board


def assert_complete(board):
    # Completeness gate: refuse to publish a board missing an expected model.
    missing = EXPECTED_MODELS - set(board)
    if missing:
        raise SystemExit(f"incomplete board, missing models: {sorted(missing)}")


def assert_null_agent_at_floor(rows):
    # A metric that rewards doing nothing cannot rank anyone.
    scores = [r["score"] for r in rows if r["model"] == NULL_AGENT]
    if not scores or mean(scores) > NULL_AGENT_CEILING:
        raise SystemExit("null agent missing or scoring above the floor")


def main():
    registration = json.loads(Path("pre_registration.json").read_text())
    corpus = json.loads(Path("data/public/scenarios.json").read_text())
    if canonical_corpus_hash(corpus) != registration["corpus_sha256"]:
        raise SystemExit("public corpus changed since pre-registration")
    if scoring_rule_hash() != registration["scoring_sha256"]:
        raise SystemExit("scoring rule changed since pre-registration")
    rows = json.loads((RESULTS / "rows.json").read_text())
    if any(r.get("run_id") != registration["run_id"] for r in rows):
        raise SystemExit("rows belong to a different run")
    expected = {(model, s["id"], n) for model in EXPECTED_MODELS | {NULL_AGENT}
                for s in corpus for n in range(REPEATS)}
    if len(rows) != len(expected) or {
            (r["model"], r["scenario_id"], r["repeat"]) for r in rows} != expected:
        raise SystemExit("unexpected or missing model/scenario pairs")
    if any(set(r["scores"]) != set(registration["judge_panel"]) for r in rows):
        raise SystemExit("inconsistent judge panel")
    assert_null_agent_at_floor(rows)
    board = aggregate(rows)
    assert_complete(board)
    archive = RESULTS / "runs" / registration["run_id"]
    checkpoint = json.loads((archive / "checkpoint.json").read_text())
    if checkpoint["rows"] != rows:
        raise SystemExit("published rows differ from completed checkpoint")
    private = checkpoint["private_means"]
    if private and not registration["sequestered_split"]:
        raise SystemExit("unexpected sequestered scores")
    if registration["sequestered_split"] and set(private) != EXPECTED_MODELS:
        raise SystemExit("incomplete sequestered scores")
    rows = exclude_non_contestants(rows)
    scores = [[r["scores"][j]["mean"] for j in registration["judge_panel"]] for r in rows]
    out = {"leaderboard": board, "bands": rank_bands(board), "run_id": registration["run_id"],
           "pre_registration": {
               "path": str(RESULTS / "pre_registration.json"),
               "sha256": hashlib.sha256(Path("pre_registration.json").read_bytes()).hexdigest()},
           "alpha": krippendorff_alpha(scores), "length_bias": length_bias_slope(rows)}
    write_same_lab_table(same_lab_recompute(aggregate, rows))
    write_gap_table(board, {m: {"score": score} for m, score in private.items()})
    (RESULTS / "pre_registration.json").write_bytes(Path("pre_registration.json").read_bytes())
    write_json(RESULTS / "leaderboard.json", out)
    record_snapshot(archive)


if __name__ == "__main__":
    main()
