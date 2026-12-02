"""Configuration loading (settings.yaml, indicators.yaml)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(os.environ.get("COUNCIL_ROOT", Path(__file__).resolve().parents[2]))
CONFIG_DIR = ROOT / "config"
PERSONA_DIR = ROOT / "personas"


def load_yaml(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@lru_cache(maxsize=1)
def settings() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "settings.yaml")


@lru_cache(maxsize=1)
def indicators() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "indicators.yaml")


@lru_cache(maxsize=1)
def assets() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "assets.yaml")


def asset_ids() -> list[str]:
    return [a["id"] for a in assets()["assets"]]


def resolve(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def paths_for(backend: str) -> dict[str, Path]:
    """Mock results go to a separate gitignored archive (REQ-12)."""
    p = settings()["paths"]
    if backend == "mock":
        return {"runs_dir": resolve(p["mock_runs_dir"]), "db_path": resolve(p["mock_db_path"])}
    return {"runs_dir": resolve(p["runs_dir"]), "db_path": resolve(p["db_path"])}


def agent_ids() -> list[str]:
    return list(settings()["agents"])
