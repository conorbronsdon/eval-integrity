"""Scenario generation (synthetic fixture, publish-ready).

A FAMILY-AWARE hard assert bars a scenario's author (or any sibling snapshot of
it) from being a contestant, and every scenario is stamped with an immutable
author_model and its synthetic provenance.
"""
import re
from eval.run import MODELS_UNDER_TEST

AUTHOR_MODEL = "gen-writer-x"  # synthetic generator, not a contestant


def family_key(model_id):
    # Normalize to vendor + base model so a sibling snapshot maps to the same key
    # (e.g. "acme-tool-1-0613" and "acme-tool-1-0301" -> "acme-tool-1").
    base = re.sub(r"-(?:[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?|[0-9]{8})$", "", model_id)
    return "-".join(base.split("-")[:3])


def assert_author_allowed(author, contestants):
    author_fam = family_key(author)
    banned = {family_key(c) for c in contestants}
    if author_fam in banned:
        raise ValueError(f"author family {author_fam} is a contestant")


def make_scenario(scenario_id, prompt, ground_truth):
    assert_author_allowed(AUTHOR_MODEL, MODELS_UNDER_TEST)
    return {
        "id": scenario_id,
        "prompt": prompt,
        "ground_truth": ground_truth,
        "author_model": AUTHOR_MODEL,   # immutable authorship stamp
        "provenance": "synthetic",
    }
