from council.config import paths_for
from council.store import SCHEMA_VERSION, RunStore


def test_save_reload_and_sqlite(tmp_path, anchors):
    st = RunStore(tmp_path / "runs", tmp_path / "db.sqlite")
    st.save("2026-11-21", "anchors.json", {"anchors": anchors})
    st.save("2026-11-21", "run_meta.json", {"status": "ok"})
    st.save("2026-11-28", "run_meta.json", {"status": "ok"})
    assert st.load("2026-11-21", "anchors.json")["anchors"][0]["anchor_id"] == anchors[0].anchor_id
    assert st.list_runs() == ["2026-11-21", "2026-11-28"]
    assert st.previous_run("2026-11-28") == "2026-11-21" and st.previous_run("2026-11-21") is None
    meta = {"backend": "mock", "status": "ok", "started_at_utc": "s", "finished_at_utc": "f", "commit_sha": "x"}
    usage = [{"call_id": "r1:a:0", "stage": "r1", "agent": "a", "model": "sonnet", "input_tokens": 10,
              "output_tokens": 5, "cost_usd": 0.01, "duration_ms": 3, "attempts": 1, "ok": True}]
    fals = [{"owner": "a", "kind": "falsifier", "anchor_id": "ust10y", "op": ">", "threshold": 5.0,
             "horizon_weeks": 4, "meaning_ko": "m"}]
    for _ in range(2):  # idempotent re-record
        st.record("2026-11-28", meta, [a.model_dump() for a in anchors], {"r1": {"a": 1}, "r3": {"a": 2}}, fals, usage,
                  {"r3": {"mean": 2.0, "median": 2.0}})
    assert st.query("SELECT version FROM schema_version") == [(SCHEMA_VERSION,)]
    assert st.query("SELECT COUNT(*) FROM anchors")[0][0] == len(anchors)
    assert st.query("SELECT round, score FROM scores ORDER BY round") == [("r1", 1), ("r3", 2)]
    assert st.query("SELECT anchor_id, op, threshold FROM falsifiers") == [("ust10y", ">", 5.0)]
    assert st.query("SELECT input_tokens, cost_usd FROM usage") == [(10, 0.01)]
    assert st.query("SELECT mean_score FROM runs") == [(2.0,)]


def test_mock_archive_isolated_from_real():
    mock, real = paths_for("mock"), paths_for("claude_cli")
    assert mock["runs_dir"] != real["runs_dir"] and mock["db_path"] != real["db_path"]
    assert mock["runs_dir"].name == "runs_mock" and mock["db_path"].name == "council_mock.sqlite"
    assert paths_for("anthropic_api") == real == paths_for("data_only")
    gi = (mock["runs_dir"].parents[1] / ".gitignore").read_text()
    assert "data/runs_mock/" in gi and "data/council_mock.sqlite" in gi
