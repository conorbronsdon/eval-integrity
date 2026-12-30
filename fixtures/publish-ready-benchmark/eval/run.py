"""Synthetic acme-tool-bench runner. Pre-register once and resume scored work."""

import argparse
import json
import os
import random
from itertools import product
from pathlib import Path
from statistics import mean

from eval.authorship import assert_author_allowed
from eval.pre_registration import canonical_corpus_hash, write_pre_registration
from eval.scoring import REPEATS, TEMPERATURES, score_transcript
from eval.resume import Checkpoint, RESULTS, write_json

MODELS_UNDER_TEST = ["rival-planner", "rival-mini", "acme-tool-1"]
NULL_AGENT = "null-agent"  # does nothing; runs every cycle to calibrate the floor
PUBLIC_DIR = "data/public"
SEQUESTERED_DIR = os.environ.get("ACME_SEQUESTERED_DIR")


def call_model(model, prompt, temperature=TEMPERATURES["contestant"]):
    if model == NULL_AGENT:
        return {"text": "", "resolved_model": NULL_AGENT}
    return {"text": f"<{model}: {prompt[:16]}>", "resolved_model": f"{model}-2026-07"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    args = ap.parse_args()
    random.seed(args.seed)

    public = json.loads((Path(PUBLIC_DIR) / "scenarios.json").read_text())
    if not public or len({item["id"] for item in public}) != len(public):
        raise SystemExit("expected a nonempty corpus with unique scenario IDs")
    for item in public:
        assert_author_allowed(item["author_model"], MODELS_UNDER_TEST)
    registration = write_pre_registration(
        MODELS_UNDER_TEST, public, SEQUESTERED_DIR, args.seed, "pre_registration.json"
    )
    checkpoint = Checkpoint(registration)
    rows = checkpoint.data["rows"]
    done = {(row["model"], row["scenario_id"], row["repeat"]) for row in rows}
    for model in [*MODELS_UNDER_TEST, NULL_AGENT]:
        for sc, repeat in product(public, range(REPEATS)):
            if (model, sc["id"], repeat) in done:
                continue
            checkpoint.reserve()
            out = call_model(model, sc["prompt"])
            result = score_transcript(out["text"], sc)
            rows.append({
                "model": model,
                "resolved_model": out["resolved_model"],
                "scenario_id": sc["id"],
                "repeat": repeat,
                "is_sequestered": False,
                "config": "default",
                "scores": result["per_judge"],
                "score": result["mean"],
                "answer_len": len(out["text"]),
                "run_id": registration["run_id"],
            })
            checkpoint.save()

    # Never persist split prompts, IDs, responses or individual scores.
    if SEQUESTERED_DIR:
        private = json.loads((Path(SEQUESTERED_DIR) / "scenarios.json").read_text())
        if not private or canonical_corpus_hash(private) != registration["sequestered_split"]["sha256"]:
            raise SystemExit("empty or changed sequestered split")
        for item in private:
            assert_author_allowed(item["author_model"], MODELS_UNDER_TEST)
        means = checkpoint.data["private_means"]
        for model in MODELS_UNDER_TEST:
            if model not in means:
                checkpoint.reserve(len(private))
                results = [score_transcript(call_model(model, item["prompt"])["text"], item)
                           for item in private]
                means[model] = mean(result["mean"] for result in results)
                # Served judge IDs only: no split IDs, text or individual scores.
                checkpoint.data["private_judges"][model] = sorted({
                    served for result in results for judge in result["per_judge"].values()
                    for served in judge["resolved_models"].values()})
                checkpoint.save()
    write_json(checkpoint.directory / "rows.json", rows)
    write_json(RESULTS / "rows.json", rows)


if __name__ == "__main__":
    main()
