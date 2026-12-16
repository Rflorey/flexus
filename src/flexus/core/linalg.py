"""The linear solvers the analyses use, and the one switch between dense and sparse.

Problems with up to DENSE_LIMIT unknowns are solved densely with LAPACK. Larger
eigenproblems go to ARPACK on sparse matrices. Static solves are always sparse.
"""

from __future__ import annotations

import numpy as np
import scipy.linalg as sla
import scipy.sparse.linalg as spla

# Unknowns; above this the eigenproblems and stability checks go sparse. The dense solvers
# hold the interpreter lock, so near this size a job's eigensolve can hold up other threads,
# such as a window's, for a second or two.
DENSE_LIMIT = 1500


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
    """
    n = A.shape[0]
    if n <= DENSE_LIMIT:
        return sla.eigh(A.toarray(), B.toarray(), subset_by_index=[0, k - 1])
    w, V = spla.eigsh(A.tocsc(), k=k, M=B.tocsc(), sigma=-1.0, which="LM")
    order = np.argsort(w)
    return w[order], V[:, order]


def largest_eigenpairs(A, B, k):
    """Eigenvalues of A x = mu B x from the largest down, and their vectors.

    A dense solve returns all of them, and a sparse solve the k largest. A and B are
    sparse and symmetric, and B is positive definite.
    """
    n = A.shape[0]
    if n <= DENSE_LIMIT:
        mu, V = sla.eigh(A.toarray(), B.toarray())
    else:
        mu, V = spla.eigsh(A.tocsc(), k=k, M=B.tocsc(), which="LA")
    order = np.argsort(mu)[::-1]
    return mu[order], V[:, order]
