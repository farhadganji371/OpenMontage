"""Boiler Academy Learning Hub — demo capture system (owner entrypoint).

    python scripts/boiler_academy_capture.py doctor
    python scripts/boiler_academy_capture.py login
    python scripts/boiler_academy_capture.py session [--probe]
    python scripts/boiler_academy_capture.py inspect
    python scripts/boiler_academy_capture.py list [--runs]
    python scripts/boiler_academy_capture.py capture courses
    python scripts/boiler_academy_capture.py capture all
    python scripts/boiler_academy_capture.py handoff --journeys courses,inside-a-course --title "..."

Thin wrapper: all logic lives in tools/browser_capture (reusable, tested).
Holds no credentials; performs no state-changing platform actions by default;
never publishes anything.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools.browser_capture.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
