"""Fail if stub patterns (unfinished-work markers, dummy text) remain in src/ and scripts/ (incl. site templates)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRS = [ROOT / "src", ROOT / "scripts"]
SUFFIXES = {".py", ".md", ".j2", ".js", ".css", ".html", ".yaml", ".json"}
# patterns are assembled from fragments so this file does not match itself
PATTERNS = {
    "todo": re.compile(r"\b" + "TO" + "DO" + r"\b"),
    "fixme": re.compile(r"\b" + "FIX" + "ME" + r"\b"),
    "not-implemented": re.compile("NotImpl" + "ementedError"),
    "pass-later": re.compile(r"pass\s*#\s*" + "la" + "ter", re.I),
    "lorem": re.compile("lorem " + "ipsum", re.I),
    "place-holder": re.compile(r"\b" + "place" + r"holder\b", re.I),
    "xxx": re.compile(r"\b" + "XX" + r"X\b"),
    "ellipsis-body": re.compile(r"^\s*def [^\n]+:\s*\n\s*\.\.\.\s*$", re.M),
}


def scan() -> list[str]:
    hits = []
    for d in DIRS:
        for p in sorted(d.rglob("*")):
            if not p.is_file() or p.suffix not in SUFFIXES or "__pycache__" in p.parts:
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            for name, rx in PATTERNS.items():
                for m in rx.finditer(text):
                    line = text.count("\n", 0, m.start()) + 1
                    hits.append(f"{p.relative_to(ROOT)}:{line}: {name}")
    return hits


def main() -> int:
    hits = scan()
    for h in hits:
        print(h)
    print(f"check_no_stubs: {'FAIL' if hits else 'OK'} ({len(hits)} hits)")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
