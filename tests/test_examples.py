"""examples/verification_report.py prints the numbers behind docs/verification.md: that it still
runs, and that the steel members in it come out as the books that they are from have them."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import flexus

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(flexus.__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def printed():
    path = [str(SRC)] + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    out = subprocess.run([sys.executable, str(ROOT / "examples" / "verification_report.py")],
                         capture_output=True, text=True, cwd=ROOT, timeout=300,
                         env=dict(os.environ, PYTHONPATH=os.pathsep.join(path)))
    assert out.returncode == 0, out.stderr
    return out.stdout


def test_verification_report_runs(printed):
    assert printed.count("|") > 50  # its markdown tables


def test_the_steel_members_are_as_the_books_have_them(printed):
    table = printed[printed.index("### Steel members"):].splitlines()[4:]
    ratios = [[float(cell) for cell in line.split("|")[4:6]] for line in table]
    assert len(ratios) == 29
    for line, (got, published) in zip(table, ratios, strict=True):
        assert abs(got - published) < 0.0101, line
    page = (ROOT / "docs" / "verification.md").read_text(encoding="utf-8")
    assert "\n".join(table) in page
