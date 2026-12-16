"""Linear static analysis: displacements and reactions under the applied loads."""

from __future__ import annotations

import numpy as np

from ...core import jobs, linalg
from .. import assembly
from ..results import StaticResult


def solve_static(model):
    """Solve the model's load case; ``Model.solve_static`` calls this."""
    K, _, ids = model.assemble()  # through the model, so a subclass can change K
    f = assembly.load_vector(model, ids)
    fixed = assembly.constrained(model, ids)
    free = ~fixed
    if not fixed.any():
        raise ValueError("model has no supports")
    u = np.zeros_like(f)
    Kff = K[free][:, free].tocsc()
    jobs.check()  # the solve can't be stopped part-way
    u[free] = linalg.solve(Kff, f[free])
    if not np.all(np.isfinite(u)):
        raise ValueError("singular stiffness matrix: check supports and connectivity")
    r = K @ u - f
    r[free] = 0.0
    return StaticResult(
        ids,
        {n: u[6 * i:6 * i + 6] for i, n in enumerate(ids)},
        {n: r[6 * i:6 * i + 6] for i, n in enumerate(ids)},
        _model=model,
        _u=u,
    )
