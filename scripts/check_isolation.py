"""REQ-01 evidence: global git config unchanged since step 0 (hash recorded in PROGRESS.md)."""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    m = re.search(r"전역 git 설정 sha256\(시작 시점\): `([0-9a-f]{64})`", (ROOT / "PROGRESS.md").read_text(encoding="utf-8"))
    if not m:
        print("isolation: no baseline hash in PROGRESS.md")
        return 1
    if subprocess.run(["git", "config", "--global", "--list"], capture_output=True).returncode != 0:
        print("isolation: no global git config on this machine (CI) — local-only check")
        return 0
    cur = hashlib.sha256(subprocess.run(["git", "config", "--global", "--list"], capture_output=True).stdout).hexdigest()
    same = cur == m.group(1)
    print(f"isolation: global git config hash {'unchanged' if same else 'CHANGED'} ({cur[:12]})")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
