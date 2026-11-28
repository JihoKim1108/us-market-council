from council import fidelity
from council.llm.mock import MockBackend


def test_pass_rule():
    assert fidelity.passes(["consistent", "consistent", "partially"])
    assert not fidelity.passes(["consistent", "consistent", "inconsistent"])
    assert not fidelity.passes(["consistent", "partially", "partially"])


def test_fidelity_mock_run(tmp_path, monkeypatch):
    monkeypatch.setattr(fidelity, "resolve", lambda p: tmp_path)
    rep = fidelity.run_all(MockBackend(), "mock", agents=["marks", "dalio"])
    assert rep["agent_count"] == 2 and rep["pass_count"] == 2
    assert all(len(p["results"]) >= 3 for p in rep["agents"].values())
    assert (tmp_path / "fidelity_mock").exists()
