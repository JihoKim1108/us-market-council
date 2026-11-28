import pytest

from council import stats as st


def test_describe():
    d = st.describe({"a": -3, "b": -1, "c": 0, "d": 0, "e": 1, "f": 2, "g": 4})
    assert d["mean"] == pytest.approx(0.43, abs=0.01)
    assert d["median"] == 0.0
    assert d["stdev"] == pytest.approx(2.06, abs=0.01)
    assert (d["min"], d["max"], d["range"]) == (-3, 4, 7)


def test_drift():
    dr = st.drift({"a": 1, "b": -2, "c": 0}, {"a": 2, "b": -2, "c": -1})
    assert dr["per_agent"] == {"a": 1, "b": 0, "c": -1}
    assert dr["n_changed"] == 2 and dr["mean_abs_shift"] == pytest.approx(0.67, abs=0.01)
    assert dr["mean_shift"] == 0.0


@pytest.mark.parametrize("mean,label", [(-4, "강한 방어"), (-2, "방어 우위"), (-0.5, "신중한 중립"), (0, "중립"),
                                         (0.8, "조건부 낙관"), (2, "낙관 우위"), (4.5, "강한 낙관"), (None, "산출 불가")])
def test_stance_label(mean, label):
    assert st.stance_label(mean) == label


def test_r2_pairs_seven():
    scores = {"a": 3, "b": 2, "c": 1, "d": 0, "e": -1, "f": -2, "g": -3}
    p = st.r2_pairs(scores, list("abcdefg"))
    assert p["ranked"] == list("abcdefg")
    assert p["targets"]["a"] == ["g"] and p["targets"]["g"] == ["a"]
    assert p["targets"]["b"] == ["f"] and p["targets"]["c"] == ["e"]
    assert p["median_agent"] == "d" and p["targets"]["d"] == ["a", "g"]


def test_r2_pairs_tie_break_by_order():
    p = st.r2_pairs({"x": 0, "y": 0, "z": 0}, ["z", "y", "x"])
    assert p["ranked"] == ["z", "y", "x"]


def test_agreement_matrix_rule():
    r3 = {"a": {"final_score": 2, "agrees_with": [{"agent": "b", "reason_ko": "."}], "disagrees_with": [{"agent": "c", "reason_ko": "."}]},
          "b": {"final_score": 2, "agrees_with": [{"agent": "a", "reason_ko": "."}], "disagrees_with": []},
          "c": {"final_score": -3, "agrees_with": [], "disagrees_with": [{"agent": "a", "reason_ko": "."}]}}
    m = st.agreement_matrix(["a", "b", "c"], r3)["matrix"]
    assert m["a"]["a"] == 1.0
    assert m["a"]["b"] == pytest.approx(1.0)          # 0.5*1 + 0.5*1
    assert m["a"]["c"] == pytest.approx(-0.5)         # 0.5*(-1) + 0.5*(1 - 2*5/10)
    assert m["a"]["c"] == m["c"]["a"]


def test_matrix_symmetric_and_bounded():
    r3 = {x: {"final_score": s, "agrees_with": [], "disagrees_with": []} for x, s in zip("abcd", [5, -5, 0, 1])}
    m = st.agreement_matrix(list("abcd"), r3)["matrix"]
    assert m["a"]["b"] == pytest.approx(-0.5)
    for a in "abcd":
        for b in "abcd":
            assert -1 <= m[a][b] <= 1 and m[a][b] == m[b][a]
