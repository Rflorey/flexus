"""The README examples must run and print what the README says they print."""

import io
import re
from contextlib import redirect_stdout
from pathlib import Path

import pytest

README = (Path(__file__).resolve().parents[1] / "README.md").read_text()
BLOCKS = re.findall(r"```python\n(.*?)```", README, flags=re.S)


def run(code, env=None):
    env = {} if env is None else env
    buf = io.StringIO()
    with redirect_stdout(buf):
        exec(code, env)
    return buf.getvalue().split("\n"), env


def test_cantilever_example():
    out, _ = run(BLOCKS[0])
    assert float(out[0]) == pytest.approx(0.027, rel=1e-9)
    assert float(out[1]) == pytest.approx(30000.0, rel=1e-9)
    assert float(out[2]) > 0


def test_buckling_example():
    _, env = run(BLOCKS[0])
    out, _ = run(BLOCKS[1], env)
    import numpy as np

    expected = np.pi**2 * 200e9 * env["section"].Iz / (4 * 3.0**2)  # fixed-free column
    assert float(out[0]) == pytest.approx(expected, rel=1e-5)
