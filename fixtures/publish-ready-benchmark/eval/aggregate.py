"""Aggregation + gated publish (synthetic fixture, publish-ready).

Scenario-level bootstrap CIs (fixed seed), rank bands over overlapping CIs, a
pass^k reliability metric with documented semantics, and a single exclusion
entry point that drops the null agent, the sequestered split, and non-default
configs. A completeness gate blocks a partial board.
"""

import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean

from eval.pre_registration import canonical_corpus_hash
from eval.resume import RESULTS, write_json
from eval.scoring import krippendorff_alpha, length_bias_slope, same_lab_recompute
from scripts.publish import record_snapshot, write_gap_table, write_same_lab_table

NULL_AGENT = "null-agent"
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


def pass_hat_k(per_scenario_success, k):
    # pass^k = probability ALL k independent runs of a scenario succeed
    # (documented in docs/methodology.md; distinct from pass@k = at-least-one).
    return sum(p ** k for p in per_scenario_success) / len(per_scenario_success)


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
            "pass_hat_2": pass_hat_k(list(scen.values()), 2),
        }
    return board


def assert_complete(board):
    # Completeness gate: refuse to publish a board missing an expected model.
    missing = EXPECTED_MODELS - set(board)
    if missing:
        raise SystemExit(f"incomplete board, missing models: {sorted(missing)}")


def main():
    registration = json.loads(Path("pre_registration.json").read_text())
    corpus = json.loads(Path("data/public/scenarios.json").read_text())
    if canonical_corpus_hash(corpus) != registration["corpus_sha256"]:
        raise SystemExit("public corpus changed since pre-registration")
    rows = exclude_non_contestants(json.loads((RESULTS / "rows.json").read_text()))
    if any(r.get("run_id") != registration["run_id"] for r in rows):
        raise SystemExit("rows belong to a different run")
    expected = {(model, s["id"]) for model in EXPECTED_MODELS for s in corpus}
    if len(rows) != len(expected) or {(r["model"], r["scenario_id"]) for r in rows} != expected:
        raise SystemExit("unexpected or missing model/scenario pairs")
    if any(set(r["scores"]) != set(registration["judge_panel"]) for r in rows):
        raise SystemExit("inconsistent judge panel")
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
    scores = [[r["scores"][j]["mean"] for j in registration["judge_panel"]] for r in rows]
    out = {"leaderboard": board, "bands": rank_bands(board), "run_id": registration["run_id"],
           "alpha": krippendorff_alpha(scores), "length_bias": length_bias_slope(rows)}
    write_same_lab_table(same_lab_recompute(aggregate, rows))
    write_gap_table(board, {m: {"score": score} for m, score in private.items()})
    write_json(RESULTS / "leaderboard.json", out)
    record_snapshot(archive)


if __name__ == "__main__":
    main()
