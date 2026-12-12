"""Synthetic acme-tool-bench runner. Pre-register once and resume scored work."""

import argparse
import json
import os
import random
from pathlib import Path
from statistics import mean

from eval.pre_registration import canonical_corpus_hash, write_pre_registration
from eval.scoring import score_transcript
from eval.resume import Checkpoint, RESULTS, write_json

MODELS_UNDER_TEST = ["rival-planner", "rival-mini", "acme-tool-1"]
PUBLIC_DIR = "data/public"
SEQUESTERED_DIR = os.environ.get("ACME_SEQUESTERED_DIR")


def call_model(model, prompt):
    return {"text": f"<{model}: {prompt[:16]}>", "resolved_model": f"{model}-2026-07"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    args = ap.parse_args()
    random.seed(args.seed)

    public = json.loads((Path(PUBLIC_DIR) / "scenarios.json").read_text())
    if not public or len({item["id"] for item in public}) != len(public):
        raise SystemExit("expected a nonempty corpus with unique scenario IDs")
    registration = write_pre_registration(
        MODELS_UNDER_TEST, public, SEQUESTERED_DIR, args.seed, "pre_registration.json"
    )
    checkpoint = Checkpoint(registration)
    rows = checkpoint.data["rows"]
    done = {(row["model"], row["scenario_id"]) for row in rows}
    for model in MODELS_UNDER_TEST:
        for sc in public:
            if (model, sc["id"]) in done:
                continue
            checkpoint.reserve()
            out = call_model(model, sc["prompt"])
            result = score_transcript(out["text"])
            rows.append({
                "model": model,
                "resolved_model": out["resolved_model"],
                "scenario_id": sc["id"],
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
        means = checkpoint.data["private_means"]
        for model in MODELS_UNDER_TEST:
            if model not in means:
                checkpoint.reserve(len(private))
                means[model] = mean(score_transcript(call_model(model, item["prompt"])["text"])["mean"]
                                    for item in private)
                checkpoint.save()
    write_json(checkpoint.directory / "rows.json", rows)
    write_json(RESULTS / "rows.json", rows)


if __name__ == "__main__":
    main()
