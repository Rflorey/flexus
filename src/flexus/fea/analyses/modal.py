"""Modal analysis: natural frequencies and mass-normalised mode shapes."""

from __future__ import annotations

import numpy as np

from ...core import jobs, linalg
from .. import assembly
from ..results import ModalResult


def solve_modal(model, n_modes=6):
    """The lowest modes of the supported model; ``Model.solve_modal`` calls this."""
    K, M, ids = model.assemble(with_mass=True)  # through the model, as in solve_static
    fixed = assembly.constrained(model, ids)
    free = ~fixed
    Kff = K[free][:, free]
    Mff = M[free][:, free]
    n = Kff.shape[0]
    if n_modes > n:
        raise ValueError("more modes requested than free dofs")
    jobs.check()  # a dense eigensolve can't be stopped part-way
    w2, V = linalg.smallest_eigenpairs(Kff, Mff, n_modes)
    w2 = np.clip(w2, 0.0, None)
    shapes = np.zeros((6 * len(ids), n_modes))
    shapes[free] = V
    return ModalResult(np.sqrt(w2) / (2 * np.pi), shapes, ids)
