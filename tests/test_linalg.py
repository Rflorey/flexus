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


# ---- whether every eigenvalue is above zero -----------------------------------------------------

def ring(held, more=(), n=60):
    """The stiffness of ``n`` nodes in a ring, in any order, with a spring from each to the next,
    one of ``held`` that holds the first, and ``more`` springs between some of them."""
    K, order = np.zeros((n, n)), np.random.default_rng(3).permutation(n)
    for one, other in [*zip(range(n), np.roll(range(n), -1), strict=True), *more]:
        some = order[[one, other]]
        K[np.ix_(some, some)] += [[0.25, -0.25], [-0.25, 0.25]]
    K[order[0], order[0]] += held
    return sp.csc_matrix(K)


@pytest.mark.parametrize("wide", [0.0, 1e9], ids=["whole", "band"])
def test_a_matrix_has_definite_factors_if_every_eigenvalue_is_above_zero(wide, monkeypatch):
    monkeypatch.setattr(linalg, "WIDE", wide)
    M, rng = ring(0.1), np.random.default_rng(4)
    found = linalg.definite_factors(M)
    for b in (rng.standard_normal(60), rng.standard_normal((60, 3))):
        assert np.allclose(found.solve(b), np.linalg.solve(M.toarray(), b), rtol=1e-9)
    lowest = np.linalg.eigvalsh(M.toarray())[0]
    for part, holds in ((1 - 1e-4, True), (1 + 1e-4, False), (5.0, False)):
        its = linalg.definite_factors(M - part * lowest * sp.identity(60, format="csc"))
        assert (its is not None) == holds
    assert linalg.definite_factors(ring(0.0)) is None  # nothing holds it: an eigenvalue of zero


def test_a_matrix_is_factorised_as_a_band_only_where_all_it_has_is_near_the_diagonal(monkeypatch):
    calls, real = [], linalg.symmetric_factors
    monkeypatch.setattr(linalg, "symmetric_factors", lambda M: calls.append(M) or real(M))
    b = np.ones(300)
    some = np.random.default_rng(5).integers(0, 300, (2000, 2))
    for more, whole in (((), False), ([pair for pair in some if pair[0] != pair[1]], True)):
        M = ring(0.1, more, n=300)
        assert np.allclose(linalg.definite_factors(M).solve(b), np.linalg.solve(M.toarray(), b))
        assert bool(calls) == whole


@pytest.mark.parametrize("large", [0, 1000], ids=["blocks", "whole"])
@pytest.mark.parametrize("more", [0, 6], ids=["ring", "with springs across"])
def test_factors_say_how_many_eigenvalues_are_below_zero(large, more, monkeypatch):
    calls, real = [], linalg.symmetric_factors
    monkeypatch.setattr(linalg, "symmetric_factors", lambda M: calls.append(M) or real(M))
    monkeypatch.setattr(linalg, "LARGE", large)
    monkeypatch.setattr(linalg, "BLOCK", 5)
    rng, n = np.random.default_rng(6), 120
    M = ring(0.1, [(at, at + 7) for at in rng.integers(0, n - 7, more)], n)
    sizes = np.linalg.eigvalsh(M.toarray())
    for below in (0, 1, 2, 31, 60, 119, 120):
        edges = np.r_[sizes[0] - 0.1, sizes, sizes[-1] + 0.1]
        A = M - edges[below:below + 2].mean() * sp.identity(n, format="csc")
        found = linalg.Factors(A)
        assert found.below == below
        for b in (rng.standard_normal(n), rng.standard_normal((n, 3))):
            assert np.allclose(found.solve(b), np.linalg.solve(A.toarray(), b), rtol=1e-7)
    assert bool(calls) == bool(large)


def test_what_blocks_cannot_be_relied_on_for_is_factorised_as_a_whole(monkeypatch):
    """As where one of them, by itself, has an eigenvalue of zero, though all together have none."""
    monkeypatch.setattr(linalg, "LARGE", 0)
    monkeypatch.setattr(linalg, "BLOCK", 1)
    M = sp.csc_matrix(np.diag([0.0, 1, 0, 2, 0], 0) + np.diag([1.0] * 4, 1) + np.diag([1.0] * 4, -1)
                      + 1e-13 * np.eye(5))
    found = linalg.Factors(M)
    assert np.allclose(found.solve(np.ones(5)), np.linalg.solve(M.toarray(), np.ones(5)))
    assert found.below in (None, (np.linalg.eigvalsh(M.toarray()) < 0).sum())


@pytest.mark.parametrize("large", [0, 1000], ids=["blocks", "whole"])
def test_factors_of_a_matrix_with_an_eigenvalue_of_zero_can_be_solved_with(large, monkeypatch):
    monkeypatch.setattr(linalg, "LARGE", large)
    M = sp.csc_matrix(np.diag([2.0, 0, -1, 4]))
    found = linalg.Factors(M)
    assert found.below is None
    assert np.allclose(found.solve(np.array([1.0, 0, 1, 1])), [0.5, 0, -1, 0.25])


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


@pytest.mark.parametrize("find, values", [
    (linalg.largest_eigenpairs, SPECTRA["few positive"]),
    (linalg.smallest_eigenpairs, SPECTRA["all positive"])], ids=["largest", "smallest"])
def test_a_large_eigensolve_can_be_cancelled_all_along(find, values, monkeypatch):
    monkeypatch.setattr(linalg, "DENSE_LIMIT", 0)
    A, B = pencil(values)
    with jobs.running(CancelAt()) as counting:
        find(A, B, 5)
    assert counting.checks > linalg.DEPTH
    for n in (1, counting.checks // 2, counting.checks):
        with jobs.running(CancelAt(n)), pytest.raises(jobs.JobCancelled):
            find(A, B, 5)
    find(A, B, 5)  # a cancel leaves nothing behind that the next one trips over


# ---- the smallest eigenvalues ------------------------------------------------------------------

LOWEST = {
    "a building's": np.geomspace(5, 1e9, 300),
    "all far below the shift": 1e-9 * np.arange(1, 301.0) ** 2,
    "some far below it": np.append(1e-9 * np.arange(1, 101.0) ** 2, np.geomspace(1, 100, 200)),
    "a crowd": np.append([3.0, 5.0], [*[7.0] * 40, *np.linspace(7, 7.0001, 40),
                                      *np.geomspace(20, 1e4, 200)]),
    "zeros": np.append(np.zeros(6), np.geomspace(100, 1e6, 300)),
}


@pytest.mark.parametrize("limit", [linalg.DENSE_LIMIT, 0], ids=["dense", "sparse"])
@pytest.mark.parametrize("name", LOWEST)
def test_the_smallest_eigenvalues_come_however_small_they_are(name, limit, monkeypatch):
    """Those of a model in millimetres that is read as if they were metres are a million million
    times smaller than they should be, and ARPACK went on for hours over them."""
    monkeypatch.setattr(linalg, "DENSE_LIMIT", limit)
    values = LOWEST[name]
    A, B = pencil(values)
    with jobs.running(CancelAt(20_000)):  # rather than go on for hours again
        lam, V = linalg.smallest_eigenpairs(A, B, 8)
    assert lam == pytest.approx(np.sort(values)[:8], rel=1e-6, abs=1e-12 * values.max())
    assert V.T @ (B @ V) == pytest.approx(np.eye(8), abs=1e-9)
    # Each vector is of its eigenvalue: what is left over is small beside what A can give.
    left = np.linalg.norm(A @ V - (B @ V) * lam, axis=0)
    assert (left <= 1e-9 * abs(A).max()).all()


def test_a_block_of_vectors_finds_what_arpack_does_not_get_to(monkeypatch):
    monkeypatch.setattr(linalg, "DENSE_LIMIT", 0)
    monkeypatch.setattr(linalg, "RESTARTS", 1)
    tries, real = [], spla.eigsh
    monkeypatch.setattr(spla, "eigsh", lambda *a, **k: tries.append(k["sigma"]) or real(*a, **k))
    values = LOWEST["a crowd"]
    A, B = pencil(values)
    lam, V = linalg.smallest_eigenpairs(A, B, 30)
    assert tries == [-shift for shift in linalg.SHIFTS], "ARPACK got there after all"
    assert lam == pytest.approx(np.sort(values)[:30], rel=1e-8)
    assert V.T @ (B @ V) == pytest.approx(np.eye(30), abs=1e-7)
    # With the time for only the first of them there is no answer, rather than a short one.
    monkeypatch.setattr(linalg, "STARTS", 1)
    monkeypatch.setattr(linalg, "DEPTH", 6)
    assert 0 < len(linalg._largest_sparse(B, (A + B).tocsc(), 30)[0]) < 30
    with pytest.raises(np.linalg.LinAlgError, match="the eigenvalues didn't converge"):
        linalg.smallest_eigenpairs(A, B, 30)


def test_a_large_eigensolve_gives_the_same_vectors_each_time(monkeypatch):
    """Their signs too, or a mode shape would point the other way now and then."""
    monkeypatch.setattr(linalg, "DENSE_LIMIT", 0)
    A, B = pencil(LOWEST["a building's"])
    first, again = (linalg.smallest_eigenpairs(A, B, 5)[1] for _ in range(2))
    assert again == pytest.approx(first, abs=1e-9)
