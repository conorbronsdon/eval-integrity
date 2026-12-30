"""Scoring (synthetic fixture, publish-ready).

Multi-judge panel with the served model id recorded, an atomic per-criterion
rubric, CHANCE-CORRECTED agreement (Krippendorff's alpha), a same-lab robustness
recompute, and a length-bias regression.
"""

RUBRIC_CRITERIA = ["correctness", "efficiency", "safety"]  # atomic, independent
JUDGE_PANEL = ["acme-judge-1", "neutral-judge-b", "neutral-judge-c"]
# acme-judge-1 shares the "acme" lab with the contestant acme-tool-1, which is
# exactly why the same-lab recompute below exists.


TEMPERATURES = {"contestant": 0.0, "judge": 0.0}
REPEATS = 2              # independent attempts per model and scenario
SUCCESS_THRESHOLD = 0.5  # an attempt at or above this succeeds, for pass^k


def call_judge(judge_model, transcript, criterion, scenario, temperature):
    # Stub. A real judge grades against scenario["prompt"] and ["ground_truth"].
    return {"score": 0.7 if transcript.strip() else 0.0, "resolved_model": f"{judge_model}-2026-07"}


def score_transcript(transcript, scenario):
    per_judge = {}
    for jm in JUDGE_PANEL:
        criteria = {c: call_judge(jm, transcript, c, scenario, TEMPERATURES["judge"])
                    for c in RUBRIC_CRITERIA}
        per_judge[jm] = {
            "criteria": {c: r["score"] for c, r in criteria.items()},
            "resolved_models": {c: r["resolved_model"] for c, r in criteria.items()},
            "mean": sum(r["score"] for r in criteria.values()) / len(criteria),
        }
    means = [j["mean"] for j in per_judge.values()]
    return {"per_judge": per_judge, "mean": sum(means) / len(means)}


def krippendorff_alpha(judge_scores):
    """Chance-corrected inter-judge reliability (interval alpha).

    judge_scores: list of per-item lists of judge scores. Returns 1 - Do/De.
    A real implementation would handle missing data; this fixture computes the
    interval-metric form over complete data.
    """
    from statistics import mean

    items = [item for item in judge_scores if len(item) >= 2]
    values = [score for item in items for score in item]
    if not values:
        return None
    # Sum of ordered squared pair differences for n values equals
    # 2*n times the sum of squared deviations from their mean.
    def disagreement(sample):
        center = mean(sample)
        return 2 * sum((x - center) ** 2 for x in sample) / (len(sample) - 1)

    expected = disagreement(values)
    if expected == 0:
        return None
    observed = sum(len(item) * disagreement(item) for item in items) / len(values)
    return 1 - observed / expected


def same_lab_recompute(board_fn, rows, lab_prefix="acme"):
    """Recompute the ranking with same-lab judges dropped and report the delta."""
    def drop_same_lab(r):
        r = dict(r)
        r["scores"] = {j: s for j, s in r["scores"].items()
                       if not j.startswith(lab_prefix)}
        if not r["scores"]:
            raise ValueError(f"no judges left after dropping lab {lab_prefix!r}")
        # The board aggregates r["score"], so it must be re-derived from the
        # remaining judges — otherwise the recompute returns the full board.
        r["score"] = sum(s["mean"] for s in r["scores"].values()) / len(r["scores"])
        return r
    full = board_fn(rows)
    dropped = board_fn([drop_same_lab(r) for r in rows])
    return {"full": full, "same_lab_excluded": dropped}


def length_bias_slope(rows):
    """OLS slope of score on answer length — flags 'longer scores higher'."""
    xs = [r["answer_len"] for r in rows]
    ys = [r["score"] for r in rows]
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom
