"""The linear solvers the analyses use, and the one switch between dense and sparse.

Problems with up to DENSE_LIMIT unknowns are solved densely with LAPACK. Larger ones stay
sparse: ARPACK finds the smallest eigenvalues, and a block Lanczos iteration of our own the
largest (_largest_sparse says why) and those that ARPACK doesn't get to. Static solves are
always sparse.
"""

from __future__ import annotations

import numpy as np
import scipy.linalg as sla
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from scipy.sparse.csgraph import reverse_cuthill_mckee

from . import jobs

# Unknowns; above this the eigenproblems and stability checks go sparse. The dense solvers
# hold the interpreter lock, so near this size a job's eigensolve can hold up other threads,
# such as a window's, for a second or two.
DENSE_LIMIT = 1500

#: How far below zero ARPACK looks for the smallest eigenvalues from; and how many times it starts
#: again from the best vectors before it tries from the next. Few models take ten such starts.
SHIFTS, RESTARTS = (1.0, 1e-4, 1e-8, 1e-12), 100

#: An eigenvalue that is a smaller part than this of the largest there can be is rounding.
ROUNDING = 1e-12
#: The band of a matrix is worth it up to this many times the power 2/3 of its size. About half of
#: that is what a frame has that is as long as it is wide and high.
WIDE = 4.0
#: From what size on a matrix is factorised in blocks, and the least size of one; and how many times
#: as large as the matrix what comes up as it is factorised may be.
LARGE, BLOCK, GROWS = 800, 48, 1e6

#: The iteration of _largest_sparse: how many vectors a block has beyond those asked for, how
#: many blocks it goes on for before it starts again from the best vectors, and how many starts.
EXTRA, DEPTH, STARTS = 4, 8, 40
#: How closely it has to know an eigenvalue, as a part of it; and how closely will do once
#: another start brings it no nearer, where rounding stands in the way.
CLOSE, CLOSE_ENOUGH = 1e-8, 1e-6


def solve(A, b):
    """Solve A x = b for a sparse A in CSC form. A singular A gives non-finite values.

    It factorises A as spsolve does, and gives spsolve's answer bit for bit, but a singular
    A raises inside SuperLU rather than warning. So no warning filter has to change, which
    keeps it safe on a worker thread: warnings.catch_warnings changes every thread's filters.
    """
    try:
        lu = spla.splu(A)
    except RuntimeError as exc:
        if "singular" not in str(exc):
            raise
        return np.full(np.shape(b), np.nan)
    return lu.solve(b)


def smallest_eigenpairs(A, B, k):
    """The k smallest eigenvalues of A x = lam B x, in ascending order, and their vectors.

    A and B are sparse and symmetric, A is positive semi-definite and B positive
    definite. The vectors are B-orthonormal.

    For large A and B, ARPACK finds those nearest a shift a little below zero. Where they are far
    smaller than the shift, they all look equally near, and it would go on for hours: a model in
    millimetres that is read as if they were metres has them a million million times too small. So
    if it isn't there soon, the shift moves closer to zero. If that doesn't do either, the last
    of them is one of a crowd that are nearly equal, and a block of vectors finds those.
    """
    n = A.shape[0]
    if n <= DENSE_LIMIT:
        return sla.eigh(A.toarray(), B.toarray(), subset_by_index=[0, k - 1])
    A, B = A.tocsc(), B.tocsc()
    # The same start each time gives the same vectors, down to their signs.
    start = np.random.default_rng(0).uniform(-1, 1, n)
    for shift in SHIFTS:
        jobs.check()
        try:
            factors = symmetric_factors(A + shift * B)

            def solve(b, factors=factors):
                jobs.check()
                return factors.solve(b)

            lam, V = spla.eigsh(A, k=k, M=B, sigma=-shift, which="LM", v0=start, maxiter=RESTARTS,
                                OPinv=spla.LinearOperator((n, n), matvec=solve, dtype=float))
        except RuntimeError:  # ARPACK's own errors are such, and that of factors that are singular
            continue
        order = np.argsort(lam)
        return lam[order], V[:, order]
    mu, V = _largest_sparse(B, (A + SHIFTS[0] * B).tocsc(), k)
    if len(mu) < k:
        raise np.linalg.LinAlgError("the eigenvalues didn't converge")
    return 1 / mu - SHIFTS[0], V / np.sqrt(mu)


def largest_eigenpairs(A, B, k):
    """The positive eigenvalues of A x = mu B x from the largest down, at most ``k`` of them, and
    their vectors.

    A and B are sparse and symmetric, and B is positive definite. The vectors are B-orthonormal.
    """
    if A.shape[0] > DENSE_LIMIT:
        return _largest_sparse(A.tocsc(), B.tocsc(), min(k, A.shape[0]))
    mu, V = sla.eigh(A.toarray(), B.toarray())
    order = np.argsort(mu)[::-1]
    mu, V = mu[order], V[:, order]
    keep = mu > ROUNDING * max(abs(mu).max(), 1e-300)
    return mu[keep][:k], V[:, keep][:, :k]


def symmetric_factors(M):
    """SuperLU's factors of a sparse, symmetric M, with its pivots taken from the diagonal: in
    the diagonal of U they have the signs of M's eigenvalues, as many of each."""
    return spla.splu(M.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0,
                     options={"SymmetricMode": True})


def _below_zero(M, factors):
    """How many eigenvalues below zero a sparse, symmetric M has, whose symmetric_factors() are
    ``factors``; or None if those can't be relied on, as where one is all but zero."""
    U = factors.U
    if (factors.perm_r != factors.perm_c).any() or abs(U.data).max() > GROWS * abs(M.data).max():
        return None
    return int((U.diagonal() < 0).sum())


def definite_factors(M):
    """The factors of a sparse, symmetric M, to solve() with, if every eigenvalue of it is above
    zero, and not only by rounding if the largest are about 1; else None.

    With its unknowns in the right order the stiffness of a frame has all it has close to its
    diagonal. Where that is so, LAPACK factorises the band many times as fast as SuperLU does the
    whole."""
    n = M.shape[0]
    order, low = _banded(M)
    if order is None:
        try:
            found = symmetric_factors(M)
        except RuntimeError as exc:
            if "singular" not in str(exc):
                raise
            return None
        holds = (found.perm_r == found.perm_c).all() and found.U.diagonal().min() > ROUNDING
        return found if holds else None
    down = low.row - low.col
    band = np.zeros((down.max(initial=0) + 1, n), order="F")
    band[down, low.col] = low.data
    try:
        band = sla.cholesky_banded(band, overwrite_ab=True, lower=True, check_finite=False)
    except np.linalg.LinAlgError:
        return None
    return _Band(order, band) if band[0].min() ** 2 > ROUNDING else None


def _banded(M):
    """The order of the unknowns of a sparse, symmetric M in which all that it has is close to its
    diagonal, and its lower half in that order; or None twice if it has no order so good that the
    band is worth it."""
    M = M.tocsr()
    order = reverse_cuthill_mckee(M, symmetric_mode=True)
    low = sp.tril(M[order][:, order], format="coo")
    wide = (low.row - low.col).max(initial=0) > WIDE * M.shape[0] ** (2 / 3)
    return (None, None) if wide else (order, low)


class _Band:
    """The Cholesky factor of a matrix, its lower ``band``, with the unknowns in this ``order``."""

    def __init__(self, order, band):
        self._order, self._band = order, band

    def solve(self, b):
        found = np.empty(b.shape)
        found[self._order] = sla.cho_solve_banded((self._band, True), b[self._order],
                                                  check_finite=False)
        return found


class Factors:
    """The factors of a sparse, symmetric M, to solve() with, that may have eigenvalues on both
    sides of zero; and how many of those are ``below`` it, None if that can't be relied on, as where
    one is all but zero.

    Like definite_factors(), it goes by the band of M, if that is worth it: in blocks, each of which
    has to do with the one before it and the one after it alone. Each is solved for and taken away,
    one after the other. What is left of the next by then has as many eigenvalues below zero as it
    adds to those of M."""

    def __init__(self, M):
        self._whole = None
        order, low = _banded(M) if M.shape[0] > LARGE else (None, None)
        if order is None or not self._in_blocks(order, low):
            try:
                self._whole = symmetric_factors(M)
                self.below = _below_zero(M, self._whole)
            except RuntimeError as exc:
                if "singular" not in str(exc):
                    raise
                # An eigenvalue is zero to the last digit: one next to that will do to solve with.
                near = ROUNDING * abs(M).max() * sp.identity(M.shape[0], format="csc")
                self._whole, self.below = symmetric_factors(M + near), None

    def _in_blocks(self, order, low):
        """Finds them from the lower half of M in this ``order``. Whether they can be relied on."""
        n, self._order, self._parts, self.below = len(order), order, [], 0
        last = np.arange(n)
        np.maximum.at(last, low.col, low.row)
        last = np.maximum.accumulate(last)  # the last that it or one before it has to do with
        low, most = low.tocsr(), GROWS * abs(low.data).max()
        start, end, some, taken = 0, BLOCK, np.zeros(0, dtype=int), np.zeros((0, 0))
        while start < n:
            own = low[start:end, start:end].toarray()
            own = own + np.tril(own, -1).T
            own[np.ix_(some, some)] -= taken
            try:
                inverse = np.linalg.inv(own)
            except np.linalg.LinAlgError:
                return False
            self.below += _negative(own)
            to = min(max(int(last[end - 1]) + 1, end + BLOCK), n)
            across = low[end:to, start:end]
            some = np.flatnonzero(np.diff(across.indptr))  # the rest has nothing to do with it
            across = across[some]
            taken = across @ (across @ inverse).T
            if not abs(taken).max(initial=0.0) <= most:
                return False
            self._parts.append((start, end, inverse, across, end + some))
            start, end = end, to
        return True

    def solve(self, b):
        if self._whole is not None:
            return self._whole.solve(b)
        x = b[self._order]
        for start, end, inverse, across, at in self._parts:
            x[start:end] = inverse @ x[start:end]
            x[at] -= across @ x[start:end]
        for start, end, inverse, across, at in reversed(self._parts):
            x[start:end] -= inverse @ (across.T @ x[at])
        found = np.empty(x.shape)
        found[self._order] = x
        return found


def _negative(M):
    """How many eigenvalues below zero the symmetric M has, by LAPACK's factors of it: as many as
    the blocks of one or two that those leave on its diagonal. Of two together one is."""
    left, pivots, _ = sla.lapack.dsytrf(M, lower=1)
    alone = pivots > 0
    return int((left.diagonal()[alone] < 0).sum() + (~alone).sum() // 2)


def _largest_sparse(A, B, k):
    """largest_eigenpairs, for large A and B.

    ARPACK can take minutes over these, or not get there at all, where nearly all of the
    eigenvalues are negative, as those of a structure that is mostly in tension are. So this
    iterates with (s B - A)^-1 B, whose eigenvalues 1 / (s - mu) are largest for the mu nearest
    below the shift s, and far apart there. The shift starts a little above them all. It moves
    down as eigenvalues are found and set aside, or else those that follow far below would be
    slow to come, and only to where the factors count none above it but those already found. It
    works on a block of vectors at a time, which finds eigenvalues that are equal, such as the
    two directions a square tower can buckle in.
    """
    n = A.shape[0]
    values, found = np.zeros(0), np.zeros((n, 0))
    # Never an eigenvalue itself, as the largest ratio alone can be: a node between two equal
    # elements moves by itself.
    size = 1.3 * abs(A.diagonal() / B.diagonal()).max()
    shift = _shift_above(A, B, size) if size else None
    if shift is None:
        return values, found
    s, factors = shift
    random = np.random.default_rng(0)
    block = min(k + EXTRA, n)
    X, before = random.standard_normal((n, block)), np.inf
    for _ in range(STARTS):
        basis, images, W = found, np.zeros((n, 0)), X
        for _ in range(DEPTH):
            jobs.check()
            W = _orthonormal(W, basis, B)
            if not W.shape[1]:
                break  # the basis holds everything that these lead to
            basis = np.hstack([basis, W])
            W = factors.solve(B @ W)
            images = np.hstack([images, W])
        V = basis[:, values.size:]
        if not V.shape[1]:
            break
        T = V.T @ (B @ images)
        nu, Y = sla.eigh((T + T.T) / 2)
        nu, Y = nu[::-1][:block], Y[:, ::-1][:, :block]
        X = V @ Y
        R = images @ Y - X * nu
        mu = s - 1 / nu
        error = np.sqrt(np.maximum((R * (B @ R)).sum(axis=0), 0)) / nu**2  # how far off mu can be

        close = CLOSE if error[0] < before / 2 else CLOSE_ENOUGH
        fits = (mu > ROUNDING * size) & (error <= close * mu)
        new = min(int(np.argmin(np.append(fits, False))), k - values.size)
        values, found = np.append(values, mu[:new]), np.hstack([found, X[:, :new]])
        X, mu, error = X[:, new:], mu[new:], error[new:]
        if values.size == k or not mu.size or mu[0] + error[0] <= ROUNDING * size:
            break
        before = np.inf if new else error[0]
        apart = 1.3 * max(mu[0] - mu[-1], 2 * error[0], 1e-3 * abs(mu[0]))
        if s - mu[0] > 4 * apart:
            lower = _counted(A, B, mu[0] + apart)
            if lower and lower[1] == (values > mu[0] + apart).sum():
                s, factors, before = mu[0] + apart, lower[0], np.inf
        X = np.hstack([X, random.standard_normal((n, new))])
    else:
        if not values.size:
            raise np.linalg.LinAlgError("the eigenvalues didn't converge")
    order = np.argsort(-values)
    return values[order], found[:, order]


def _shift_above(A, B, size):
    """A shift s above every eigenvalue mu of A x = mu B x, about twice the largest at most, and
    the factors of s B - A; or None if there is no positive eigenvalue. ``size`` is about how large
    the entries of A and B say that they can be."""
    def clear(power):
        """Whether ``size`` times 2 to the ``power`` is above them all: it and the factors."""
        jobs.check()
        counted = _counted(A, B, size * 2.0**power)
        return (size * 2.0**power, counted[0]) if counted and counted[1] == 0 else None

    rounding = low = -40  # 2**-40 is about ROUNDING
    high = step = 4
    while (shift := clear(high)) is None:
        if high > 100:
            raise np.linalg.LinAlgError("the eigenvalues have no upper bound")
        low, high, step = high, high + step, 2 * step
    if low == rounding and clear(low):
        return None
    while high - low > 1:
        middle = (low + high) // 2
        if closer := clear(middle):
            high, shift = middle, closer
        else:
            low = middle
    return shift


def _counted(A, B, s):
    """The factors of s B - A, and how many eigenvalues mu of A x = mu B x are above s; or None if
    the factors can't be relied on, as where s is all but one of them."""
    M = s * B - A
    try:
        factors = symmetric_factors(M)
    except RuntimeError as exc:
        if "singular" not in str(exc):
            raise
        return None
    count = _below_zero(M, factors)
    return None if count is None else (factors, count)


def _orthonormal(W, V, B):
    """The columns of W made B-orthonormal to each other and to V's, which are so already, without
    those that depend on the others."""
    for again in (False, True, True):
        W = W - V @ (V.T @ (B @ W))
        size, Q = sla.eigh(W.T @ (B @ W))
        # Once more takes off what rounding left the first time. What it leaves little of was
        # nothing but that.
        keep = size > (0.5 if again else 1e-18 * size[-1])
        W = W @ (Q[:, keep] / np.sqrt(size[keep]))
        if not W.shape[1] or (again and keep.all()):
            break
    return W
