"""Committee statistics computed by code, never by the LLM (REQ-07)."""
from __future__ import annotations

import statistics
from typing import Any

from council.config import settings


def describe(scores: dict[str, int]) -> dict[str, Any]:
    vals = list(scores.values())
    if not vals:
        return {"n": 0, "mean": None, "median": None, "stdev": None, "min": None, "max": None, "range": None}
    return {
        "n": len(vals),
        "mean": round(statistics.fmean(vals), 2),
        "median": float(statistics.median(vals)),
        "stdev": round(statistics.pstdev(vals), 2),   # population SD over the committee
        "min": min(vals),
        "max": max(vals),
        "range": max(vals) - min(vals),
    }


def drift(r1: dict[str, int], r3: dict[str, int]) -> dict[str, Any]:
    per = {a: r3[a] - r1[a] for a in r3 if a in r1}
    return {
        "per_agent": per,
        "n_changed": sum(1 for v in per.values() if v != 0),
        "mean_abs_shift": round(statistics.fmean(abs(v) for v in per.values()), 2) if per else None,
        "mean_shift": (round(statistics.fmean(r3[a] for a in per) - statistics.fmean(r1[a] for a in per), 2)
                       if per else None),
    }


def stance_label(mean: float | None) -> str:
    if mean is None:
        return "산출 불가"
    for band in settings()["stance_bands"]:
        if mean <= band["max"]:
            return band["label"]
    return settings()["stance_bands"][-1]["label"]


def agreement_matrix(agents: list[str], r3: dict[str, dict]) -> dict[str, Any]:
    """M[a][b] in [-1, 1].
    explicit(a,b) = mean of a's view of b and b's view of a, where agrees_with = +1,
    disagrees_with = -1, not mentioned = 0.
    proximity(a,b) = 1 - 2 * |score_a - score_b| / max_distance   (max_distance=10)
    M = (1 - w) * explicit + w * proximity, w = distance_weight (0.5). Diagonal = 1."""
    cfg = settings()["agreement"]
    w, maxd = float(cfg["distance_weight"]), float(cfg["max_distance"])
    present = [a for a in agents if a in r3]

    def view(a: str, b: str) -> float:
        if b in {x["agent"] for x in r3[a].get("agrees_with", [])}:
            return float(cfg["explicit_agree"])
        if b in {x["agent"] for x in r3[a].get("disagrees_with", [])}:
            return float(cfg["explicit_disagree"])
        return 0.0

    m: dict[str, dict[str, float]] = {}
    for a in present:
        m[a] = {}
        for b in present:
            if a == b:
                m[a][b] = 1.0
                continue
            explicit = (view(a, b) + view(b, a)) / 2
            prox = 1 - 2 * abs(r3[a]["final_score"] - r3[b]["final_score"]) / maxd
            m[a][b] = round(max(-1.0, min(1.0, (1 - w) * explicit + w * prox)), 3)
    pairs = [(a, b, m[a][b]) for i, a in enumerate(present) for b in present[i + 1:]]
    pairs.sort(key=lambda t: t[2])
    return {"agents": present, "matrix": m, "rule": agreement_matrix.__doc__.split("\n", 1)[1].strip(),
            "most_aligned": [list(p) for p in pairs[-3:][::-1]], "most_opposed": [list(p) for p in pairs[:3]]}


def r2_pairs(r1_scores: dict[str, int], agent_order: list[str]) -> dict[str, Any]:
    """Sort by R1 score (desc, ties by configured order) and pair 1<->7, 2<->6, 3<->5;
    the median (4th) rebuts the weakest claim of both extremes."""
    ranked = sorted(r1_scores, key=lambda a: (-r1_scores[a], agent_order.index(a)))
    targets: dict[str, list[str]] = {a: [] for a in ranked}
    n = len(ranked)
    for i in range(n // 2):
        a, b = ranked[i], ranked[n - 1 - i]
        targets[a].append(b)
        targets[b].append(a)
    median = None
    if n % 2 == 1:
        median = ranked[n // 2]
        targets[median] = [ranked[0], ranked[-1]] if n > 1 else []
    return {"ranked": ranked, "targets": targets, "median_agent": median}


def compute_all(agents: list[str], r1: dict[str, dict], r3: dict[str, dict]) -> dict[str, Any]:
    r1s = {a: r1[a]["score"] for a in agents if a in r1}
    r3s = {a: r3[a]["final_score"] for a in agents if a in r3}
    d3 = describe(r3s)
    return {
        "r1": describe(r1s), "r3": d3, "r1_scores": r1s, "r3_scores": r3s,
        "drift": drift(r1s, r3s),
        "stance_label_ko": stance_label(d3["mean"]),
        "agreement": agreement_matrix(agents, r3) if r3 else None,
        "ranking_r1": sorted(r1s, key=lambda a: (-r1s[a], agents.index(a))),
        "ranking_r3": sorted(r3s, key=lambda a: (-r3s[a], agents.index(a))),
        "assets": asset_distribution(r3) if any(o.get("asset_views") for o in r3.values()) else None,
    }


def asset_distribution(outputs: dict[str, dict]) -> dict:
    """Per asset/horizon: counts over participating agents (abstentions counted apart),
    plurality view among voters (None on a tie or too few voters) and each agent's view."""
    from council.config import asset_ids, assets
    min_voters = int(assets().get("min_voters", 3))
    dist: dict = {}
    for a in asset_ids():
        dist[a] = {}
        for h in ("short", "mid"):
            by_agent = {}
            for agent, out in outputs.items():
                for v in out.get("asset_views", []) or []:
                    if v["asset"] == a and v["horizon"] == h:
                        by_agent[agent] = v["view"]
            counts = {k: sum(1 for x in by_agent.values() if x == k) for k in ("확대", "중립", "축소")}
            abstain = sum(1 for x in by_agent.values() if x == "기권")
            voters = sum(counts.values())
            top = max(counts.values()) if voters else 0
            leaders = [k for k, n in counts.items() if n == top and n > 0]
            dist[a][h] = {"counts": counts, "abstain": abstain, "voters": voters,
                          "enough": voters >= min_voters,
                          "plurality": leaders[0] if len(leaders) == 1 and voters >= min_voters else None,
                          "by_agent": by_agent}
    return dist
