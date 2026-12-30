# Changelog

All notable changes to eval-integrity are documented here. This project adheres to [Semantic Versioning](https://semver.org/).

## Unreleased

### Fixed

- `scripts/check_result.py` accepted three kinds of audit it should have rejected: ratings of PRESENT with no evidence, gaps rated HARDENING where the methodology says INVALIDATING without conditions, and N/A on checks that always apply (33 of 36 checks could be N/A and still pass `--require-ready`). All three now exit 2.
- The publish-ready and hardened fixtures did not do what their keys claimed. Neither ran a null agent (LB1), and both kept one served judge ID per judge instead of one per call (JV1). The hardened fixture never called its agreement function (JV2). The publish-ready fixture called the square of a mean score pass^2 (ST4), barred sibling snapshots but not sizes (CT2), and did not link its board to a published registration (PR4). Both kept the author guard (CT1) in a helper nothing called. The code now matches the keys.
- CT1 PRESENT needs a guard that actually runs, and Step 5 now spot-checks PRESENT ratings as well as ABSENT ones.
- CT2 is consistent about sibling sizes: a guard that bars snapshots but not sizes is PARTIAL.
- CT1 to CT3 are N/A when people wrote the scenarios. JV1 PARTIAL now means served IDs are recorded for some judge calls; recording only the requested ID is ABSENT.
- PR3 covers released runs: a registration dated after its own results is ABSENT even when the current code is correct.
- Restore scored rows when resuming the publish-ready fixture and reserve each simulated charge before work. Archive runs separately by configuration and reject stale or incomplete public rows.
- Calculate scenario means before aggregation, join overlapping confidence bands transitively, and report undefined judge agreement and unavailable split gaps as null. Generate the documented comparison tables.
- Supply the actual pinned Python 3.11 requirements for both runnable fixtures. CI now exercises their tests and public run commands.
- Clarify that a canonical set hash ignores input order. Register presentation order separately when it matters.
- `fixtures/weak-benchmark/expected-result.json`: LB7 was PARTIAL while the leaderboard-publishing dimension was ABSENT. That is inconsistent with the roll-up the other fixtures follow (e.g. weak `reproducibility` is PARTIAL with sub-checks PARTIAL/ABSENT/ABSENT). The evidence (a hand-maintained README table the pipeline never produces) matches the methodology's ABSENT definition, so LB7 is now ABSENT. The verdict is unchanged.

### Changed
- Roll-up wording in `SKILL.md` Step 3 and every `methodology/*.md`: "ABSENT when none are" was ambiguous. A literal reading (no sub-check PRESENT) contradicted the fixtures, so the rule now reads "ABSENT only when every applicable sub-check is ABSENT; PARTIAL otherwise". That is the rule all three fixtures follow once weak LB7 is fixed (above).
- Each methodology file's `## Dimension roll-up` footer set ABSENT from one key sub-check (e.g. "RE1 ABSENT"), contradicting the rule above it. The footers now use the same rule. They also say that the key sub-check being ABSENT makes the dimension INVALIDATING (a severity, not a status); LB4 only when an excluded row can reach the board.

### Added

- **CT6, contestants never receive the answers.** Nothing covered this before. Audits now have 37 sub-checks, so the checker rejects a `result.json` from an earlier version as missing CT6.
- PR1 requires the scoring rule (judge prompt, criteria, weights, thresholds, aggregation) as a sixth pre-registered field.
- Export calibration inputs without their answer keys with `scripts/prepare_fixture.py`. Check results for coverage and consistent roll-ups or compare a recorded audit against expected sub-checks with `scripts/check_result.py`.
- `tests/test_expected_results.py` (stdlib only) and a `test` workflow. They check that every fixture scores every methodology sub-check, that dimension statuses follow the roll-up rule, that each dimension's `severity` is the worst severity among its gap sub-checks (or `NONE`), and that verdicts follow gap severities.

## [0.1.0] — 2026-07-13

Initial release. Extracted and upgraded from a benchmark-credibility auditor that lived in a larger skills collection.

### Added
- **Orchestrator `SKILL.md`** — read-only, model-invocable audit. Intake ($ARGUMENTS = path to a benchmark repo, default cwd), one subagent per dimension loading its methodology file (sequential inline fallback when no subagent tool), a verification pass, and a report. Writes both a markdown report and a `result.json`.
- **`methodology/`** — one file per dimension (pre-registration, contamination, holdout-hygiene, judge-validity, statistical-honesty, reproducibility, leaderboard-publishing), each split into individually-scoreable sub-checks with the evidence that satisfies each, severity guidance, and concrete fixes. This fixes the earlier "one dimension = one status" granularity problem.
- **`schema/result.schema.json`** — JSON Schema for the machine-readable audit result, keyed by dimension and sub-check, for CI trend-tracking.
- **`fixtures/`** — three synthetic benchmark repos (`weak-benchmark`, `hardened-benchmark`, `publish-ready-benchmark`) with an `expected-result.json` each, so the auditor's calibration is checkable. `publish-ready-benchmark` names its holdout a "sequestered split" to exercise the concept-search rule.

### Design principles carried forward
- **A grep miss is weak evidence of ABSENT** — search by concept before rating anything absent.
- **Evidence is mandatory** — `file:line` or an explicit searched-and-found-nothing note.
- **Read-only** — the audit never edits the benchmark, re-runs an eval, or touches a leaderboard.
