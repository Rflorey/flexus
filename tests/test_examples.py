"""examples/verification_report.py prints the numbers behind docs/verification.md: that it still
runs, and that the steel members in it come out as the books that they are from have them."""

import itertools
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


def rows(printed, code):
    """The rows of the table of the steel members to ``code``, and the numbers in each, all of which
    the page has too."""
    lines = printed[printed.index(f"### Steel members to {code}"):].splitlines()
    table = list(itertools.takewhile(str.strip, lines[4:]))
    page = (ROOT / "docs" / "verification.md").read_text(encoding="utf-8")
    assert "\n".join(lines[:4] + table) in page
    return [(line, [float(cell) for cell in line.split("|")[4:-1]]) for line in table]


def test_the_steel_members_are_as_the_books_have_them(printed):
    members = rows(printed, "EN 1993-1-1")
    assert len(members) == 29
    for line, (got, published) in members:
        assert abs(got - published) < 0.0101, line


def test_the_steel_members_to_aisc_360_are_as_its_examples_have_them(printed):
    members = rows(printed, "AISC 360-22")
    assert len(members) == 28
    for line, (lrfd, its_lrfd, asd, its_asd) in members:
        assert lrfd == pytest.approx(its_lrfd, rel=0.01), line
        assert asd == pytest.approx(its_asd, rel=0.01), line
