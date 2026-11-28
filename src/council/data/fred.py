"""FRED collection (keyless CSV endpoint, optional official API) and parsing."""
from __future__ import annotations

import csv
import io
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

import httpx

from council.config import settings

log = logging.getLogger(__name__)


class FredError(RuntimeError):
    pass


@dataclass
class Series:
    fred_id: str
    observations: list[tuple[date, float | None]]
    fetched_at_utc: str
    source_url: str
    via: str = "csv"
    missing_dates: list[date] = field(default_factory=list)

    def valid(self) -> list[tuple[date, float]]:
        return [(d, v) for d, v in self.observations if v is not None]

    def value_on(self, d: date) -> float | None:
        for od, v in self.observations:
            if od == d:
                return v
        return None


def parse_csv(text: str) -> list[tuple[date, float | None]]:
    """Parse a fredgraph.csv body. Header may be `observation_date` or `DATE`;
    missing values may be `.` or empty."""
    text = text.lstrip("﻿")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        raise FredError("empty CSV")
    header = [h.strip() for h in rows[0]]
    if len(header) < 2 or header[0].lower() not in ("observation_date", "date"):
        raise FredError(f"unexpected CSV header: {header!r}")
    out: list[tuple[date, float | None]] = []
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        d = date.fromisoformat(row[0].strip())
        raw = row[1].strip() if len(row) > 1 else ""
        if raw in ("", "."):
            out.append((d, None))
        else:
            out.append((d, float(raw)))
    return out


def csv_url(fred_id: str) -> str:
    return f"{settings()['fred']['base_url']}?id={fred_id}"


def public_url(fred_id: str) -> str:
    return f"https://fred.stlouisfed.org/series/{fred_id}"


def _get_with_retry(client: httpx.Client, url: str, params: dict | None = None) -> httpx.Response:
    cfg = settings()["fred"]
    attempts = int(cfg["max_attempts"])
    last: Exception | None = None
    for i in range(attempts):
        try:
            r = client.get(url, params=params)
            if r.status_code == 200:
                return r
            last = FredError(f"HTTP {r.status_code}")
        except httpx.HTTPError as e:
            last = e
        if i < attempts - 1:
            time.sleep(float(cfg["backoff_base_seconds"]) * (2**i))
    raise FredError(f"failed after {attempts} attempts: {last}")


def make_client() -> httpx.Client:
    cfg = settings()["fred"]
    return httpx.Client(
        headers={"User-Agent": cfg["user_agent"]},
        timeout=float(cfg["timeout_seconds"]),
        follow_redirects=True,
    )


def fetch_series(fred_id: str, client: httpx.Client | None = None) -> Series:
    """Fetch via keyless CSV; fall back to the official API when FRED_API_KEY is set."""
    own = client is None
    client = client or make_client()
    try:
        try:
            r = _get_with_retry(client, csv_url(fred_id))
            obs = parse_csv(r.text)
            via = "csv"
        except (FredError, ValueError) as csv_err:
            key = os.environ.get("FRED_API_KEY")
            if not key:
                raise
            log.warning("CSV fetch failed for %s (%s); trying official API", fred_id, csv_err)
            r = _get_with_retry(
                client,
                settings()["fred"]["api_url"],
                params={"series_id": fred_id, "api_key": key, "file_type": "json"},
            )
            obs = parse_api_json(r.json())
            via = "api"
        return Series(
            fred_id=fred_id,
            observations=obs,
            fetched_at_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            source_url=public_url(fred_id),
            via=via,
            missing_dates=[d for d, v in obs if v is None],
        )
    finally:
        if own:
            client.close()


def parse_api_json(payload: dict) -> list[tuple[date, float | None]]:
    out: list[tuple[date, float | None]] = []
    for o in payload.get("observations", []):
        raw = str(o.get("value", "")).strip()
        out.append((date.fromisoformat(o["date"]), None if raw in ("", ".") else float(raw)))
    return out


def series_from_csv_text(fred_id: str, text: str, fetched_at_utc: str) -> Series:
    obs = parse_csv(text)
    return Series(
        fred_id=fred_id,
        observations=obs,
        fetched_at_utc=fetched_at_utc,
        source_url=public_url(fred_id),
        via="fixture",
        missing_dates=[d for d, v in obs if v is None],
    )
