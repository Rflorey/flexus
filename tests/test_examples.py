"""examples/verification_report.py prints the numbers behind docs/verification.md.

Nothing else runs it, so check here that it still runs while the package moves.
"""

import os
import subprocess
import sys
from pathlib import Path

import frame3d

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(frame3d.__file__).resolve().parents[1]


def test_verification_report_runs():
    path = [str(SRC)] + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    out = subprocess.run([sys.executable, str(ROOT / "examples" / "verification_report.py")],
                         capture_output=True, text=True, cwd=ROOT, timeout=300,
                         env=dict(os.environ, PYTHONPATH=os.pathsep.join(path)))
    assert out.returncode == 0, out.stderr
    assert out.stdout.count("|") > 50  # its markdown tables
