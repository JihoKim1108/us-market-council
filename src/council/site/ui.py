"""research-ui v2 integration (B5, RV-16): vendored copy of the hub's design system.

The files under vendor/research-ui/v2 are copied verbatim from the hub repository
(jihokim1108.github.io/assets/research-ui/v2); scripts/check_ui_sync.py verifies the hashes."""
from __future__ import annotations

import html
import shutil
from pathlib import Path

from council.config import resolve

UI_REL = "vendor/research-ui/v2/"


def ui_dir() -> Path:
    return resolve("vendor/research-ui/v2")


def partial(name: str, **kw: str) -> str:
    s = (ui_dir() / "partials" / name).read_text(encoding="utf-8").rstrip("\n")
    for k, v in kw.items():
        s = s.replace("{{" + k + "}}", v)
    if "{{" in s:
        raise ValueError(f"unfilled template token in {name}")
    return s


def head(base: str) -> str:
    return partial("head.html", ASSET=base + UI_REL)


def site_header() -> str:
    return partial("site-header.html", CUR_HOME="", CUR_PF="", CUR_INV=' aria-current="page"', CUR_APT="")


def site_footer(sources_html: str, disclaimer: str, generated_html: str) -> str:
    return partial("site-footer.html", SOURCES=sources_html, DISCLAIMER=f"<p>{html.escape(disclaimer)}</p>",
                   GENERATED=generated_html)


def copy_assets(out: Path) -> None:
    dst = out / UI_REL
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(ui_dir(), dst, ignore=shutil.ignore_patterns("README.md", "partials"))
