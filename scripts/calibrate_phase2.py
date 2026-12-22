"""Run the walk-forward calibration from the repository root.

    python scripts/calibrate_phase2.py --assets 1861

Read-only: it reads recorded bars and prints a table. It changes no setting and writes nothing.
The logic lives in backend/app/evaluation/calibrate.py and is covered by backend/tests.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def main() -> int:
    python = BACKEND / ".venv" / "Scripts" / "python.exe"
    if not python.exists():
        print(f"backend virtual environment not found at {python}", file=sys.stderr)
        return 1
    cmd = [str(python), "-m", "app.evaluation.calibrate", *sys.argv[1:]]
    return subprocess.call(cmd, cwd=BACKEND)


if __name__ == "__main__":
    raise SystemExit(main())
