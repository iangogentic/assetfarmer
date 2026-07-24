#!/usr/bin/env python3
"""assetfarmer test runner — plain-assert scripts, no framework.

Runs every tests/test_*.py in its own interpreter; a test passes iff it exits
0. `farmer selfcheck` calls this. Exit code = number of failing tests.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent


def main() -> int:
    tests = sorted(HERE.glob("test_*.py"))
    if not tests:
        print("no tests found"); return 1
    failures = []
    for t in tests:
        start = time.time()
        proc = subprocess.run([sys.executable, str(t)], cwd=REPO,
                              capture_output=True, text=True)
        dur = time.time() - start
        status = "PASS" if proc.returncode == 0 else "FAIL"
        print(f"[{status}] {t.name} ({dur:.1f}s)")
        if proc.returncode != 0:
            failures.append(t.name)
            tail = ((proc.stdout or "") + (proc.stderr or "")).strip()
            print("  " + "\n  ".join(tail.splitlines()[-15:]))
    print(f"\n{len(tests) - len(failures)}/{len(tests)} test files passed")
    if failures:
        print("failed:", ", ".join(failures))
    return len(failures)


if __name__ == "__main__":
    raise SystemExit(main())
