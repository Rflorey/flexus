"""flexus.core.linalg: the solvers the analyses share."""

import warnings

import numpy as np
import pytest
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from flexus.core import jobs, linalg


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


# ---- the largest eigenvalues -------------------------------------------------------------------

NEGATIVE = -np.random.default_rng(7).uniform(0, 1, 300)
SPECTRA = {
    "few positive": np.append(NEGATIVE, [1e-3, 2e-4, 1e-5]),
    "one, and tiny": np.append(NEGATIVE, 3e-7),
    "six equal": np.append(NEGATIVE, [0.5] * 6 + [0.2]),
    "far apart": np.append(NEGATIVE, [1.0, 1e-2, 1e-4, 1e-4, 9e-5, 1e-6]),
    "zeros": np.append(NEGATIVE, [0.0] * 200 + [1e-2, 1e-3]),
    "all positive": -NEGATIVE,
    "none positive": NEGATIVE,
    "nothing": np.zeros(40),
    "two": np.array([-0.2, 0.3]),
    "one": np.array([0.7]),
}


def pencil(values):
    """Symmetric matrices A and B in CSC form, B positive definite, for which A x = mu B x has the
    eigenvalues ``values``, with entries of B as far apart as those of a frame's stiffness."""
    rng, n = np.random.default_rng(1), len(values)
    L = np.eye(n) + np.tril(rng.uniform(-0.4, 0.4, (n, n)) * (rng.random((n, n)) < 0.02), -1)
    L *= 10 ** rng.uniform(0, 2, n)[:, None]
    return sp.csc_matrix(L * values @ L.T), sp.csc_matrix(L @ L.T)


@pytest.mark.parametrize("limit", [linalg.DENSE_LIMIT, 0], ids=["dense", "sparse"])
@pytest.mark.parametrize("name", SPECTRA)
def test_the_largest_eigenvalues_are_the_positive_ones_from_the_top(name, limit, monkeypatch):
    monkeypatch.setattr(linalg, "DENSE_LIMIT", limit)
    values = SPECTRA[name]
    A, B = pencil(values)
    mu, V = linalg.largest_eigenpairs(A, B, 5)
    assert mu == pytest.approx(np.sort(values[values > 0])[::-1][:5], rel=1e-9)
    assert V.shape == (len(values), len(mu))
    assert V.T @ (B @ V) == pytest.approx(np.eye(len(mu)), abs=1e-9)
    # Each vector is of its eigenvalue: what is left over is small beside what B gives.
    left, beside = A @ V - (B @ V) * mu, B @ V
    assert (np.linalg.norm(left, axis=0) <= 1e-6 * np.linalg.norm(beside, axis=0)).all()


def test_an_eigenvalue_that_does_not_come_is_left_out_and_none_at_all_is_an_error(monkeypatch):
    monkeypatch.setattr(linalg, "DENSE_LIMIT", 0)
    A, B = pencil(SPECTRA["far apart"])
    monkeypatch.setattr(linalg, "STARTS", 1)
    mu, V = linalg.largest_eigenpairs(A, B, 5)
    assert 0 < len(mu) < 5 and V.shape[1] == len(mu)
    assert mu == pytest.approx([1.0, 1e-2, 1e-4, 1e-4, 9e-5][:len(mu)], rel=1e-6)
    monkeypatch.setattr(linalg, "DEPTH", 1)
    with pytest.raises(np.linalg.LinAlgError, match="the eigenvalues didn't converge"):
        linalg.largest_eigenpairs(*pencil(SPECTRA["few positive"]), 5)


def test_eigenvalues_above_a_shift_are_counted_or_else_the_factors_are_not_used():
    values = SPECTRA["far apart"]
    A, B = pencil(values)
    for shift in (2.0, 0.5, 5e-3, 2e-6, -0.5):
        factors, above = linalg._counted(A, B, shift)
        assert above == (values > shift).sum()
        x = np.linspace(-1, 1, len(values))
        assert factors.solve(shift * (B @ x) - A @ x) == pytest.approx(x, abs=1e-6)
    # At an eigenvalue there are no factors, nor without a pivot on the diagonal.
    one = sp.identity(2, format="csc")
    assert linalg._counted(one, one, 1.0) is None
    assert linalg._counted(sp.csc_matrix([[0.0, 1.0], [1.0, 0.0]]), one, 0.0) is None


class CancelAt(jobs.Progress):
    """A job's progress that cancels at its n-th check."""

    def __init__(self, n=None):
        self.n, self.checks = n, 0

    def check(self):
        self.checks += 1
        if self.checks == self.n:
            raise jobs.JobCancelled


def test_a_large_eigensolve_can_be_cancelled_all_along(monkeypatch):
    monkeypatch.setattr(linalg, "DENSE_LIMIT", 0)
    A, B = pencil(SPECTRA["few positive"])
    with jobs.running(CancelAt()) as counting:
        linalg.largest_eigenpairs(A, B, 5)
    assert counting.checks > linalg.DEPTH
    for n in (1, counting.checks // 2, counting.checks):
        with jobs.running(CancelAt(n)), pytest.raises(jobs.JobCancelled):
            linalg.largest_eigenpairs(A, B, 5)
