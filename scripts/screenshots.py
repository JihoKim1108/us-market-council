"""Render site pages at 360px and 1280px, save screenshots, report horizontal overflow.

Usage: python scripts/screenshots.py <site_dir> [out_dir]
Browsers are installed inside .venv (PLAYWRIGHT_BROWSERS_PATH=.venv/ms-playwright).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".venv" / "ms-playwright"))

from playwright.sync_api import sync_playwright  # noqa: E402

PAGES = ["index.html", "archive.html", "methodology.html"]
WIDTHS = [360, 1280]


def main() -> int:
    site = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2] if len(sys.argv) > 2 else ROOT / "reports" / "screens").resolve()
    out.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for w in WIDTHS:
            ctx = browser.new_context(viewport={"width": w, "height": 900}, device_scale_factor=1)
            page = ctx.new_page()
            for name in PAGES:
                page.goto((site / name).as_uri())
                page.wait_for_timeout(300)
                overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                shot = out / f"{site.name}_{name.replace('.html', '')}_{w}.png"
                page.screenshot(path=str(shot), full_page=True)
                results.append({"page": name, "width": w, "horizontal_overflow_px": overflow, "screenshot": str(shot.relative_to(ROOT))})
            page.goto((site / "index.html").as_uri())
            for tab in ("tab-compare", "tab-matrix"):
                page.click(f"#{tab}")
                page.wait_for_timeout(200)
                overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                shot = out / f"{site.name}_index_{tab}_{w}.png"
                page.screenshot(path=str(shot), full_page=True)
                results.append({"page": f"index.html#{tab}", "width": w, "horizontal_overflow_px": overflow,
                                "screenshot": str(shot.relative_to(ROOT))})
            ctx.close()
        browser.close()
    (out / f"{site.name}_report.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
    bad = [r for r in results if r["horizontal_overflow_px"] > 0]
    for r in results:
        print(f"{r['page']:24s} {r['width']:5d}px overflow={r['horizontal_overflow_px']}px -> {r['screenshot']}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
