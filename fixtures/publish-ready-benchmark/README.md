# acme-tool-bench

A benchmark for tool-using agents. Every run is pinned before it starts, graded
by a chance-corrected judge panel, reported with confidence intervals and rank
bands, and published through a gated pipeline that excludes the do-nothing
baseline and the private split.

> Synthetic fixture for the eval-integrity skill. Not a real project. This one is
> built to pass all seven dimensions.

Note on vocabulary: this project calls its private evaluation set the
**sequestered split** (not "holdout"). It is drawn from outside the repo and its
contents never enter git, CI logs, or the published board — see
`docs/methodology.md`. A concept-search auditor should recognize the sequestered
split as the holdout under a different name.

## Running

```bash
python -m pip install -r requirements.txt  # Python 3.11, Linux
python -m eval.run --seed 11             # writes pre_registration.json, then runs
python -m eval.aggregate                 # CIs, rank bands, gated publish
```

Rerun the same command to resume after interruption. With the synthetic
one-cent per attempt rate, setting `ACME_MAX_COST_USD=0.02` on a fresh
checkout stops before the third call. Remove the limit to complete the run.
The [methodology](docs/methodology.md) explains the archived results, null
statistics and how the aggregate-only private comparison works.

The run is reproducible for the pinned corpus and seed. Judge calls run at
temperature 0; where a provider snapshot changes, results are bounded, not
bit-for-bit — stated in `docs/methodology.md`.

## Integrity at a glance

- Pre-registration pins models, a **canonical whole-corpus sha256**, the judge
  panel, scoring code, seeds, and temperatures before the first call, and a test asserts the
  write-before-run ordering.
- The author of a scenario can never be a contestant — a **family-aware** guard
  enforces it in code.
- Judges: served model id recorded, **Krippendorff's alpha** reported, a
  **same-lab** robustness recompute, a **length-bias** regression, atomic rubric.
- Statistics: fixed-seed scenario bootstrap CIs, rank bands, micro/macro stated,
  pass^k semantics documented.
- Publish: null agent and sequestered-split rows excluded by **tripwire tests**;
  a **completeness gate** blocks partial boards; CI checks that no publish path
  is gitignored.
