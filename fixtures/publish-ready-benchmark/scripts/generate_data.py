"""Scenario generation (synthetic fixture, publish-ready).

A FAMILY-AWARE hard assert bars a scenario's author (or any sibling snapshot of
it) from being a contestant, and every scenario is stamped with an immutable
author_model and its synthetic provenance.
"""
from eval.authorship import assert_author_allowed
from eval.run import MODELS_UNDER_TEST

AUTHOR_MODEL = "gen-writer-x"  # synthetic generator, not a contestant


def make_scenario(scenario_id, prompt, ground_truth):
    assert_author_allowed(AUTHOR_MODEL, MODELS_UNDER_TEST)
    return {
        "id": scenario_id,
        "prompt": prompt,
        "ground_truth": ground_truth,
        "author_model": AUTHOR_MODEL,   # immutable authorship stamp
        "provenance": "synthetic",
    }
