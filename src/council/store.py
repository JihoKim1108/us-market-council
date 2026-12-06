"""JSON archive (data/runs/YYYY-MM-DD/) + SQLite history (REQ-12, REQ-17)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from pydantic import BaseModel

SCHEMA_VERSION = 2

RUN_FILES = ["anchors.json", "brief.json", "r1.json", "r2.json", "r3.json", "cio.json", "stats.json",
             "falsifier_check.json", "scorecard.json", "usage.json", "run_meta.json", "calendar.json",
             "scenario_check.json", "charts.json"]

DDL = [
    "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)",
    """CREATE TABLE IF NOT EXISTS runs (run_date TEXT PRIMARY KEY, backend TEXT, status TEXT,
        started_at TEXT, finished_at TEXT, commit_sha TEXT, mean_score REAL, median_score REAL)""",
    """CREATE TABLE IF NOT EXISTS anchors (run_date TEXT, anchor_id TEXT, value REAL, display TEXT,
        unit TEXT, obs_date TEXT, freshness TEXT, fetched_at_utc TEXT, source_url TEXT,
        PRIMARY KEY (run_date, anchor_id))""",
    """CREATE TABLE IF NOT EXISTS scores (run_date TEXT, agent TEXT, round TEXT, score INTEGER,
        PRIMARY KEY (run_date, agent, round))""",
    """CREATE TABLE IF NOT EXISTS falsifiers (run_date TEXT, owner TEXT, kind TEXT, anchor_id TEXT,
        op TEXT, threshold REAL, horizon_weeks INTEGER, meaning_ko TEXT)""",
    """CREATE TABLE IF NOT EXISTS usage (run_date TEXT, call_id TEXT, stage TEXT, agent TEXT, model TEXT,
        input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, cache_creation_tokens INTEGER,
        cost_usd REAL, duration_ms INTEGER, attempts INTEGER, ok INTEGER)""",
    # v2: asset-class views, committee calls and scored outcomes
    """CREATE TABLE IF NOT EXISTS asset_views (run_date TEXT, agent TEXT, round TEXT, asset TEXT, horizon TEXT,
        view TEXT, confidence REAL)""",
    """CREATE TABLE IF NOT EXISTS asset_calls (run_date TEXT, asset TEXT, horizon TEXT, view TEXT)""",
    """CREATE TABLE IF NOT EXISTS outcomes (scored_on TEXT, run_date TEXT, owner TEXT, asset TEXT, horizon TEXT,
        view TEXT, start_date TEXT, end_date TEXT, value REAL, unit TEXT, band REAL, realised TEXT, hit INTEGER,
        PRIMARY KEY (run_date, owner, asset, horizon))""",
]
MIGRATIONS = {1: 2}   # v1 -> v2 only adds tables (created above by IF NOT EXISTS)


def to_jsonable(obj: Any) -> Any:
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    return obj


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(to_jsonable(obj), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


class RunStore:
    def __init__(self, runs_dir: Path, db_path: Path):
        self.runs_dir = Path(runs_dir)
        self.db_path = Path(db_path)

    def run_dir(self, run_date: str) -> Path:
        return self.runs_dir / run_date

    def save(self, run_date: str, name: str, obj: Any) -> Path:
        p = self.run_dir(run_date) / name
        write_json(p, obj)
        return p

    def load(self, run_date: str, name: str, default: Any = None) -> Any:
        return read_json(self.run_dir(run_date) / name, default)

    def list_runs(self) -> list[str]:
        if not self.runs_dir.exists():
            return []
        return sorted(p.name for p in self.runs_dir.iterdir()
                      if p.is_dir() and (p / "run_meta.json").exists())

    def previous_run(self, run_date: str) -> str | None:
        prev = [d for d in self.list_runs() if d < run_date]
        return prev[-1] if prev else None

    # ------------------------------------------------------------ sqlite
    def connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.db_path)
        for stmt in DDL:
            con.execute(stmt)
        row = con.execute("SELECT version FROM schema_version").fetchone()
        if row is None:
            con.execute("INSERT INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,))
        elif row[0] != SCHEMA_VERSION:
            if MIGRATIONS.get(row[0]) != SCHEMA_VERSION:
                raise RuntimeError(f"unsupported sqlite schema version {row[0]} (expected {SCHEMA_VERSION})")
            con.execute("UPDATE schema_version SET version = ?", (SCHEMA_VERSION,))
        con.commit()
        return con

    def record(self, run_date: str, meta: dict, anchors: list[dict], scores: dict[str, dict[str, int]],
               falsifiers: list[dict], usage: list[dict], stats: dict | None,
               asset_views: dict[str, dict[str, list]] | None = None, asset_calls: list[dict] | None = None,
               scorecard: dict | None = None) -> None:
        con = self.connect()
        try:
            with con:
                for t in ("runs", "anchors", "scores", "falsifiers", "usage", "asset_views", "asset_calls"):
                    con.execute(f"DELETE FROM {t} WHERE run_date = ?", (run_date,))
                con.executemany("INSERT INTO asset_views VALUES (?,?,?,?,?,?,?)", [
                    (run_date, agent, rnd, v["asset"], v["horizon"], v["view"], v.get("confidence"))
                    for rnd, by_agent in (asset_views or {}).items() for agent, vs in by_agent.items() for v in vs])
                con.executemany("INSERT INTO asset_calls VALUES (?,?,?,?)", [
                    (run_date, c["asset"], c["horizon"], c["view"]) for c in (asset_calls or [])])
                con.executemany("INSERT OR REPLACE INTO outcomes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
                    (run_date, r["run_date"], r["owner"], r["asset"], r["horizon"], r["view"], r["start_date"],
                     r["end_date"], r["value"], r["unit"], r["band"], r["realised"], 1 if r["hit"] else 0)
                    for r in (scorecard or {}).get("scored", [])])
                con.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?)", (
                    run_date, meta.get("backend"), meta.get("status"), meta.get("started_at_utc"),
                    meta.get("finished_at_utc"), meta.get("commit_sha"),
                    (stats or {}).get("r3", {}).get("mean"), (stats or {}).get("r3", {}).get("median")))
                con.executemany("INSERT INTO anchors VALUES (?,?,?,?,?,?,?,?,?)", [
                    (run_date, a["anchor_id"], a["value"], a["display"], a["unit"], a["obs_date"],
                     a["freshness"], a["fetched_at_utc"], a["source_url"]) for a in anchors])
                con.executemany("INSERT INTO scores VALUES (?,?,?,?)", [
                    (run_date, agent, rnd, sc) for rnd, m in scores.items() for agent, sc in m.items()])
                con.executemany("INSERT INTO falsifiers VALUES (?,?,?,?,?,?,?,?)", [
                    (run_date, f["owner"], f["kind"], f["anchor_id"], f["op"], f["threshold"],
                     f.get("horizon_weeks"), f.get("meaning_ko", "")) for f in falsifiers])
                con.executemany("INSERT INTO usage VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
                    (run_date, u["call_id"], u["stage"], u.get("agent"), u.get("model"), u.get("input_tokens", 0),
                     u.get("output_tokens", 0), u.get("cache_read_tokens", 0), u.get("cache_creation_tokens", 0),
                     u.get("cost_usd", 0.0), u.get("duration_ms", 0), u.get("attempts", 1),
                     1 if u.get("ok", True) else 0) for u in usage])
        finally:
            con.close()

    def query(self, sql: str, params: tuple = ()) -> list[tuple]:
        con = self.connect()
        try:
            return con.execute(sql, params).fetchall()
        finally:
            con.close()
