"""Jinja2 prompt templates (.md) for every round."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

_DIR = Path(__file__).parent


@lru_cache(maxsize=1)
def env() -> Environment:
    return Environment(loader=FileSystemLoader(str(_DIR)), undefined=StrictUndefined,
                       keep_trailing_newline=True, autoescape=False)


def render(_template: str, **ctx) -> str:
    return env().get_template(f"{_template}.md").render(**ctx)
