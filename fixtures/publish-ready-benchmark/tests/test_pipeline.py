"""Exercise the synthetic runner from a clean directory with no external calls."""
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from eval import aggregate, run, scoring
from eval.pre_registration import canonical_corpus_hash


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    public = root / "data/public"
    public.mkdir(parents=True)
    source = Path(__file__).resolve().parents[1] / "data/public/scenarios.json"
    (public / "scenarios.json").write_bytes(source.read_bytes())
    monkeypatch.chdir(root)
    monkeypatch.setattr(run, "SEQUESTERED_DIR", None)
    monkeypatch.setenv("ACME_MAX_COST_USD", "1")
    monkeypatch.setattr("sys.argv", ["run", "--seed", "11"])
    return root


def read(name):
    return json.loads(Path(name).read_text())


def test_budget_is_reserved_before_calls_and_restarts(project, monkeypatch):
    stub = Mock(wraps=run.call_model)
    monkeypatch.setattr(run, "call_model", stub)
    for budget, expected in [("0", 0), ("0.02", 2), ("0.02", 2)]:
        monkeypatch.setenv("ACME_MAX_COST_USD", budget)
        with pytest.raises(SystemExit, match="cost cap"):
            run.main()
        assert stub.call_count == expected
        assert not Path("data/results/rows.json").exists()
    monkeypatch.setenv("ACME_MAX_COST_USD", "0.24")
    run.main()
    before = read("data/results/rows.json")
    assert len(before) == 24
    run.main()
    assert stub.call_count == 24
    assert read("data/results/rows.json") == before


def test_crash_retains_completed_scores(project, monkeypatch):
    first = run.call_model
    calls = []

    def interrupt(model, prompt):
        calls.append((model, prompt))
        if len(calls) == 3:
            raise RuntimeError("simulated interruption")
        return first(model, prompt)

    monkeypatch.setattr(run, "call_model", interrupt)
    with pytest.raises(RuntimeError):
        run.main()
    run.main()
    assert len(calls) == 25
    assert calls[2] == calls[3]
    assert len(read("data/results/rows.json")) == 24


def test_new_seed_keeps_prior_archive_and_blocks_stale_rows(project, monkeypatch):
    run.main()
    original = read("pre_registration.json")
    history = project / "data/results/runs" / original["run_id"]
    monkeypatch.setattr("sys.argv", ["run", "--seed", "12"])
    monkeypatch.setenv("ACME_MAX_COST_USD", "0")
    with pytest.raises(SystemExit):
        run.main()
    assert read("pre_registration.json")["run_id"] != original["run_id"]
    assert read(history / "pre_registration.json") == original
    assert len(read(history / "rows.json")) == 24
    with pytest.raises(SystemExit, match="different run"):
        aggregate.main()


def test_public_surfaces_and_incomplete_panel(project):
    run.main()
    aggregate.main()
    folder = Path("data/results")
    payload = read(folder / "leaderboard.json")
    assert payload["alpha"] is None
    assert set(payload["leaderboard"]) == aggregate.EXPECTED_MODELS
    assert all(row["gap"] is None for row in read(folder / "gap_table.json").values())
    assert "same_lab_excluded" in read(folder / "same_lab_table.json")
    rows = read(folder / "rows.json")
    (folder / "rows.json").write_text(json.dumps(rows[1:]))
    with pytest.raises(SystemExit, match="pairs"):
        aggregate.main()


def test_null_agent_runs_at_the_floor_and_stays_off_the_board(project, monkeypatch):
    run.main()
    rows = read("data/results/rows.json")
    assert {r["score"] for r in rows if r["model"] == run.NULL_AGENT} == {0}
    aggregate.main()
    assert run.NULL_AGENT not in Path("data/results/leaderboard.json").read_text()
    monkeypatch.setattr(aggregate, "NULL_AGENT_CEILING", -1)
    with pytest.raises(SystemExit, match="floor"):
        aggregate.main()


def test_scoring_change_after_registration_blocks_publication(project, monkeypatch):
    run.main()
    monkeypatch.setattr(aggregate, "scoring_rule_hash", lambda: "edited")
    with pytest.raises(SystemExit, match="scoring rule changed"):
        aggregate.main()


def test_board_links_its_published_registration(project):
    import hashlib
    run.main()
    aggregate.main()
    link = read("data/results/leaderboard.json")["pre_registration"]
    assert hashlib.sha256(Path(link["path"]).read_bytes()).hexdigest() == link["sha256"]


def test_sequestered_data_stays_out_of_results(project, monkeypatch):
    private = project.parent / "private"
    private.mkdir()
    (private / "scenarios.json").write_text(json.dumps([
        {"id": "hidden-id", "prompt": "hidden-prompt", "author_model": "gen-writer-x"}]))
    monkeypatch.setattr(run, "SEQUESTERED_DIR", str(private))
    run.main()
    aggregate.main()
    gap = read("data/results/gap_table.json")
    assert all(record["gap"] == 0 for record in gap.values())
    for path in project.rglob("*.json"):
        assert "hidden-" not in path.read_text()


def test_scenario_repeats_have_equal_weight():
    rows = [dict(model="m", scenario_id=sid, score=score)
            for sid, score in [("a", 0.1), ("a", 0.9), ("b", 1.0)]]
    assert aggregate.aggregate(rows)["m"]["score"] == 0.75
    assert aggregate.aggregate(rows) == aggregate.aggregate(rows[::-1])


def test_pass_hat_needs_every_attempt_to_succeed():
    rows = [dict(model="m", scenario_id=sid, score=score)
            for sid, score in [("a", 0.9), ("a", 0.9), ("b", 0.9), ("b", 0.1)]]
    assert aggregate.aggregate(rows)["m"]["pass_hat_2"] == 0.5


def test_alpha_uses_observations_not_python_object_identity():
    # For two items with binary scores [0, 1] and [0, 0], Do and De are both .5.
    assert scoring.krippendorff_alpha([[0, 1], [0, 0]]) == pytest.approx(0)
    assert scoring.krippendorff_alpha([[1, 1], [0, 0]]) == 1
    assert scoring.krippendorff_alpha([[1, 1], [1, 1]]) is None


def test_interval_bridge_and_separate_band():
    board = {name: dict(score=score, ci_low=low, ci_high=high)
             for name, score, low, high in [
                 ("a", .9, .4, 1), ("b", .8, .7, .9),
                 ("c", .5, .4, .6), ("d", .1, 0, .2)]}
    assert aggregate.rank_bands(board) == [["a", "b", "c"], ["d"]]


def test_corpus_hash_ignores_set_order_but_detects_edits():
    items = [{"id": "a", "prompt": "one"}, {"id": "b", "prompt": "two"}]
    digest = canonical_corpus_hash(items)
    assert digest == canonical_corpus_hash(items[::-1])
    assert digest != canonical_corpus_hash(items[:1])
    items[1]["prompt"] = "new"
    assert digest != canonical_corpus_hash(items)


def test_publication_preserves_other_staged_work(project):
    import subprocess
    from scripts.publish import PUBLISH_PATHS, commit_publish

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    git("init", "-q")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.org")
    git("config", "commit.gpgsign", "false")
    Path("notes").write_text("unrelated")
    git("add", "notes")
    run.main()
    aggregate.main()
    assert commit_publish()
    assert set(git("ls-tree", "-r", "--name-only", "HEAD").splitlines()) == set(PUBLISH_PATHS)
    assert git("diff", "--cached", "--name-only") == "notes"
    assert not commit_publish()
    Path(".gitignore").write_text("data/results/gap_table.json\n")
    with pytest.raises(SystemExit, match="gitignored"):
        commit_publish()


@pytest.mark.parametrize("name", ["data/results/leaderboard.json", "data/results/gap_table.json",
                                   "data/results/same_lab_table.json", "data/results/rows.json",
                                   "data/public/scenarios.json", "checkpoint"])
def test_changed_publication_snapshot(project, name):
    import subprocess
    from scripts.publish import commit_publish
    subprocess.run(["git", "init", "-q"], check=True)
    run.main()
    aggregate.main()
    if name == "checkpoint":
        name = next(Path("data/results/runs").glob("*/checkpoint.json"))
    Path(name).write_text("[]")
    with pytest.raises(SystemExit, match="changed since aggregation"):
        commit_publish()
    assert subprocess.check_output(["git", "diff", "--cached", "--name-only"]) == b""


def test_ignore_check_requires_a_repository(project):
    from scripts.publish import assert_no_publish_path_gitignored
    with pytest.raises(SystemExit, match="could not check"):
        assert_no_publish_path_gitignored()


def test_runner_rows_cannot_be_reweighted_or_substituted(project):
    run.main()
    path = Path("data/results/rows.json")
    rows = read(path)
    path.write_text(json.dumps(rows + rows[:1]))
    with pytest.raises(SystemExit, match="pairs"):
        aggregate.main()
    rows[0]["score"] = 0.1
    path.write_text(json.dumps(rows))
    with pytest.raises(SystemExit, match="checkpoint"):
        aggregate.main()
    rows[0]["scores"].clear()
    path.write_text(json.dumps(rows))
    with pytest.raises(SystemExit, match="judge panel"):
        aggregate.main()


def test_run_refuses_a_contestant_authored_scenario(project):
    path = Path("data/public/scenarios.json")
    corpus = read(path)
    corpus[0]["author_model"] = "rival-large"
    path.write_text(json.dumps(corpus))
    with pytest.raises(ValueError, match="contestant"):
        run.main()
    assert not Path("pre_registration.json").exists()


def test_author_family_guard():
    from eval.authorship import assert_author_allowed
    assert_author_allowed("separate-model", ["acme-tool-1-0301"])
    with pytest.raises(ValueError, match="contestant"):
        assert_author_allowed("acme-tool-1-0613", ["acme-tool-1-0301"])
    with pytest.raises(ValueError, match="contestant"):
        assert_author_allowed("rival-large", ["rival-mini"])
    for suffix in ["0613", "2026-07", "2026-07-11", "20260711"]:
        with pytest.raises(ValueError, match="contestant"):
            assert_author_allowed(f"rival-mini-{suffix}", ["rival-mini"])
