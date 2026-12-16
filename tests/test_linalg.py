"""flexus.core.linalg: the solvers the analyses share."""

import warnings

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from flexus.core import linalg


def test_solve_gives_spsolves_answer_bit_for_bit():
    rng = np.random.default_rng(1)
    n = 40
    dense = rng.standard_normal((n, n)) * (rng.random((n, n)) < 0.2) + n * np.eye(n)
    A = sp.csc_matrix(dense)
    b = rng.standard_normal(n)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", spla.MatrixRankWarning)
        expected = spla.spsolve(A, b)
    assert np.array_equal(linalg.solve(A, b), expected)


def test_solve_changes_no_warning_filter_so_it_is_safe_in_a_thread(monkeypatch):
    calls = []

    def spy(name):
        real = getattr(warnings, name)

        def call(*args, **kwargs):
            calls.append(name)
            return real(*args, **kwargs)

        return call

    singular = sp.csc_matrix(np.array([[1.0, 2.0], [2.0, 4.0]]))
    regular = sp.csc_matrix(np.array([[2.0, 1.0], [1.0, 2.0]]))
    with monkeypatch.context() as patch:  # undone before pytest reports anything
        for name in ("catch_warnings", "simplefilter", "filterwarnings", "resetwarnings"):
            patch.setattr(warnings, name, spy(name))
        answers = linalg.solve(singular, np.ones(2)), linalg.solve(regular, np.ones(2))
    assert calls == [], "solve changed the warning filters, which every thread shares"
    assert np.isnan(answers[0]).all() and np.allclose(answers[1], [1 / 3, 1 / 3])
