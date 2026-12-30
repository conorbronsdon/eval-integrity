# eval-integrity

> **Maintenance mode.** This project is stable and receives security fixes. New features aren't planned, but issues and pull requests are still welcome.

**If you published this benchmark's numbers, would they survive an adversarial reviewer?**

<p align="center">
  <img src="docs/demo.gif" width="820"
       alt="Terminal demo: eval-integrity shows the weak fixture's expected-result.json (verdict not_publish_ready), then a seven-dimension roll-up table comparing the weak, hardened, and publish-ready calibration fixtures — ABSENT/PARTIAL/PRESENT per dimension mapping to verdicts not_publish_ready, gradable_with_caveats, and publish_ready." />
</p>

Most benchmark repos have a runner and a leaderboard but lack the integrity scaffolding that makes a published score mean what it appears to mean. `eval-integrity` is a read-only auditor for LLM evaluation and benchmark repos. It checks for that scaffolding across seven dimensions, names what is missing, rates whether each gap *invalidates a published number* or merely *hardens credibility*, and emits both a markdown report and a machine-readable `result.json`.

It never edits your benchmark, re-runs an eval, or touches a leaderboard. It reports and offers fixes; applying them is your call.

## The seven dimensions

Each maps to a way a benchmark's numbers get dismissed in review. Each has its own [methodology file](methodology/) with individually-scoreable sub-checks — so a finding is "CT5 (no published holdout gap) is ABSENT," not a vague "contamination: partial."

| # | Dimension | The question it asks | Defeats |
|---|-----------|----------------------|---------|
| 1 | [Pre-registration](methodology/pre-registration.md) | Is the run's definition fixed on disk *before* results exist? | "You re-ran until it looked good." |
| 2 | [Contamination](methodology/contamination.md) | Are corpus authors (and their family) barred as contestants? Can a contestant see the answers? Is there a private holdout with a published gap? | "The author's model graded the author's exam." |
| 3 | [Holdout hygiene](methodology/holdout-hygiene.md) | Can holdout content leak via CI logs, artifacts, transcripts, or errors? | "Your private set is in your CI logs." |
| 4 | [Judge validity](methodology/judge-validity.md) | Is the judge pinned to the served model? Chance-corrected agreement? Same-lab, length, halo controls? | "Your judge drifted / favors its own family / rewards length." |
| 5 | [Statistical honesty](methodology/statistical-honesty.md) | Do headline numbers carry CIs? Micro vs macro? pass@k vs pass^k? Multiplicity? | "That ranking is sampling noise." |
| 6 | [Reproducibility](methodology/reproducibility.md) | Deterministic re-run path, cost caps/resume, pinned environment? | "No one can re-run this." |
| 7 | [Leaderboard & publishing](methodology/leaderboard-publishing.md) | Are null-agent/holdout/non-default rows kept out by tripwire tests, and does the publish path ship what the docs promise? | "A do-nothing agent ranks mid-board" / "the table your docs promise is never written." |

A benchmark that passes all seven is one whose headline number a skeptical reviewer has to take seriously.

## How it scores

- Every **sub-check** is scored independently: **PRESENT** (implemented AND enforced in code or a test), **PARTIAL** (documented or half-built, not enforced), **ABSENT** (no evidence), or **N/A**. Sub-checks roll up to a dimension status; dimensions roll up to a verdict (`publish_ready` / `gradable_with_caveats` / `not_publish_ready`).
- Every gap carries a **severity** — **INVALIDATING** (a reviewer can throw out the number) or **HARDENING** (weakens credibility, doesn't invalidate) — and a **concrete fix** (the file to add, the guard to write, the test to add).
- Evidence is mandatory: a `file:line` for every finding, or an explicit "searched X, Y, Z — found nothing."
- **A grep miss is not proof of ABSENT.** The methodology grep patterns carry one benchmark's vocabulary; your repo may call the same concept something else (a holdout named a "sequestered split", a judge named a "grader"). The auditor searches by *concept* — reading the scoring entry points, CI, and docs — before rating anything ABSENT.

## Install

Clone the repo into your project's skills directory. That is the whole installation:

```bash
git clone https://github.com/conorbronsdon/eval-integrity your-project/.claude/skills/eval-integrity
```

Clone to `~/.claude/skills/eval-integrity` instead to make it available in every project. With [skills.sh](https://skills.sh), `npx skills add https://github.com/conorbronsdon/eval-integrity --skill eval-integrity` installs it into the current project (add `-g` for a user-level install).

Then, in Claude Code, run `/eval-integrity` from a benchmark repo, or pass a path: `/eval-integrity /path/to/benchmark`. The directory name becomes the command; `methodology/`, `schema/`, and `fixtures/` ride along and load only when the audit runs.

## Fixtures — the credibility proof

An auditor you can't calibrate is just an opinion. [`fixtures/`](fixtures/) holds three small, obviously-synthetic benchmark repos (fake project names like `acme-agent-bench`) with an `expected-result.json` for each, stating what a correct audit should find:

- [`weak-benchmark/`](fixtures/weak-benchmark/) — violates most dimensions (test data committed, no seed, the judge is also a contestant, a cherry-picked leaderboard). Expected verdict: `not_publish_ready`.
- [`hardened-benchmark/`](fixtures/hardened-benchmark/) — mixed: pre-registration and null-agent exclusion are solid; agreement is not chance-corrected, the author guard is exact-match-only, several tables are unwired. Expected verdict: `gradable_with_caveats`.
- [`publish-ready-benchmark/`](fixtures/publish-ready-benchmark/) — passes all seven. It deliberately calls its holdout a **"sequestered split"** so a purely grep-based auditor would falsely score the holdout checks ABSENT — the fixture exercises the concept-search rule. Expected verdict: `publish_ready`.

Give the auditor a separate copy of the inputs. The original fixture
directories contain the answer keys, so do not use them directly for blind
evaluation. From a Git checkout, export one fixture to a fresh location with
a neutral name.

```bash
python3 scripts/prepare_fixture.py hardened-benchmark /tmp/benchmark-a
```

The exporter copies tracked inputs, omits the answer key, removes Python
module docstrings and comments, and strips explicit verdict hints from the
fixture overview. It preserves executable statements. It leaves research
evidence such as methodology claims and tests intact, so someone familiar
with the suite may still recognize the fixture.

In a separate session, provide only the exported directory and the audit
instructions with their methodology and schema. Keep the original fixtures
out of that session. Ask for an audit saved outside the benchmark. After
the run, compare the result with the key.

```bash
python3 scripts/check_result.py /tmp/audit-a/result.json --expect fixtures/hardened-benchmark/expected-result.json
```

The report compares status **and** severity by sub-check ID. It ignores
ordering, timestamps and variations in wording. Check the evidence and
quality of fixes by hand. An accurate verdict can still hide errors on
individual checks.

## Schema & CI trend-tracking

Every audit writes a `result.json` conforming to [`schema/result.schema.json`](schema/result.schema.json): `{audited_commit, date, verdict, dimensions: {<name>: {status, severity, sub_checks: [{id, status, evidence: [{file, line, note}], fix}]}}}`. Because it is per-sub-check and diffable, a benchmark can commit each audit and track its integrity trend over time — catch a regression the day a refactor drops a tripwire test, not the day a reviewer does.

### Check a completed audit

```bash
python3 scripts/check_result.py result.json
python3 scripts/check_result.py result.json --require-ready --evidence-root /path/to/audited-checkout
```

The standard-library checker applies the audit rules beyond the structural
JSON schema. Include a severity on every sub-check and dimension, evidence
for every rating, and a concrete fix for every gap. It rejects a gap rated
HARDENING where its methodology rule is always INVALIDATING, and N/A on a
check that applies to every benchmark or to any benchmark with a holdout. It checks
methodology coverage, duplicate IDs, roll-ups, the calendar date, and the
overall verdict. It never executes the benchmark or verifies the substance
of an evidence citation.

When checking a release, supply the independent full SHA of the audited
checkout. For example, from this repository in a CI job with a clean target,

```sh
python3 scripts/check_result.py result.json --require-ready --evidence-root "$CHECKOUT" --expect-commit "$AUDITED_SHA"
```

`--expect-commit` accepts 40 or 64 hexadecimal digits. A short prefix, dirty
snapshot marker, calibration fixture or different revision in the report fails
the comparison. This checks the report's declaration. The caller must provide
the matching, unchanged checkout. An open PR gets a cross-reference to the
gap on the audited revision. Keep the gap in the verdict until the fix is
verified on the revision being scored.

For a stricter check, `--evidence-root` verifies every cited local file
and one-based, nonblank line against the checkout you supply. Use the exact
audited revision. Missing or out-of-tree references fail. Explicit
`searched: ...` records without a line are listed separately for manual
review and cannot support PRESENT. These checks establish that a locator
resolves. They cannot prove a statement or reproduce a search.
`--require-ready` fails any verdict other than `publish_ready`.

Exit 0 means the audit is internally consistent and satisfies requested
checks. Exit 1 marks a revision or calibration mismatch, failed evidence check or failure of `--require-ready`.
Exit 2 marks invalid input or an inconsistent audit. By default, a correctly
scored weak benchmark passes validation.

## Origin

Extracted and upgraded from hardening a private agent benchmark for grant review — the seven dimensions are the attacks that review surfaced. The framework was generalized: no repo-specific paths, and the single-status-per-dimension scoring was split into individually-scoreable sub-checks.


## Disclaimer

*This is an independent personal project, not affiliated with, sponsored by, or endorsed by any company. All views expressed are my own.*

## More from me

- [avoid-ai-writing](https://github.com/conorbronsdon/avoid-ai-writing): a skill that audits and rewrites text to remove AI writing patterns.
- [What I'm building](https://conorbronsdon.com/builds/?utm_source=github&utm_medium=referral&utm_campaign=repo-readme&utm_content=eval-integrity): agent skills, MCP servers and creator tools.
- [Chain of Thought](https://chainofthought.show/?utm_source=github&utm_medium=referral&utm_campaign=repo-readme&utm_content=eval-integrity): conversations with the people shipping AI systems.

## License

MIT — see [LICENSE](LICENSE).
