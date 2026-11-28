"""Fail if stub patterns (unfinished-work markers, dummy text) remain in src/ and scripts/ (incl. site templates)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE_DIRS = [ROOT / "src", ROOT / "scripts"]
DOC_FILES = [ROOT / "README.md", ROOT / "REPORT.md", ROOT / "PROGRESS.md"]
SUFFIXES = {".py", ".md", ".j2", ".js", ".css", ".html", ".yaml", ".json"}
# patterns are assembled from fragments so this file does not match itself
PATTERNS = {
    "todo": re.compile(r"\b" + "TO" + "DO" + r"\b"),
    "fixme": re.compile(r"\b" + "FIX" + "ME" + r"\b"),
    "not-implemented": re.compile("NotImpl" + "ementedError"),
    "pass-later": re.compile(r"pass\s*#\s*" + "la" + "ter", re.I),
    "lorem": re.compile("lorem " + "ipsum", re.I),
    "place-holder": re.compile(r"\b" + "place" + r"holder\b", re.I),
    "template-marker": re.compile(r"__" + r"[A-Z][A-Z_]+" + r"__(?![a-z(])"),
    "xxx": re.compile(r"\b" + "XX" + r"X\b"),
    "ellipsis-body": re.compile(r"^\s*def [^\n]+:\s*\n\s*\.\.\.\s*$", re.M),
}


def _hits(p: Path, patterns: dict) -> list[str]:
    text = p.read_text(encoding="utf-8", errors="replace")
    out = []
    for name, rx in patterns.items():
        for m in rx.finditer(text):
            out.append(f"{p.relative_to(ROOT)}:{text.count(chr(10), 0, m.start()) + 1}: {name}")
    return out


def scan() -> list[str]:
    hits = []
    for d in CODE_DIRS:
        for p in sorted(d.rglob("*")):
            if p.is_file() and p.suffix in SUFFIXES and "__pycache__" not in p.parts:
                hits += _hits(p, PATTERNS)
    # prose documents may mention the words above; only unfilled template markers are banned there
    docs = sorted((ROOT / "docs").rglob("*.md")) + [f for f in DOC_FILES if f.exists()]
    for p in docs:
        hits += _hits(p, {"template-marker": PATTERNS["template-marker"]})
    return hits


def main() -> int:
    hits = scan()
    for h in hits:
        print(h)
    print(f"check_no_stubs: {'FAIL' if hits else 'OK'} ({len(hits)} hits)")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
