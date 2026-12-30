"""Member axes: the local frame of a straight member, from its two end points."""

from __future__ import annotations

import numpy as np

_GLOBAL_Z = np.array([0.0, 0.0, 1.0])
#: The 'up' that many_axes takes for a near-vertical member, as Project.member_up does: its
#: section's depth then points along -X, so a frame drawn in the X-Z plane bends every member
#: about its local y axis, which is global Y.
VERTICAL_UP = (-1.0, 0.0, 0.0)
_GLOBAL_Y = np.array([0.0, 1.0, 0.0])
#: local_axes takes global Y for the default 'up' of a member whose axis is closer to
#: global Z than this, as a cosine: a near-vertical member.
VERTICAL_LIMIT = 0.999


def local_axes(p1, p2, roll=0.0, up=None):
    """Return the 3x3 rotation matrix whose rows are the local x, y, z axes.

    The local z axis is the component of ``up`` perpendicular to the
    member (global Z by default, global Y for near-vertical members).
    ``roll`` then rotates the section about local x, in radians.
    """
    p1 = np.asarray(p1, dtype=float)
    p2 = np.asarray(p2, dtype=float)
    d = p2 - p1
    length = np.linalg.norm(d)
    if length == 0.0:
        raise ValueError("beam has zero length")
    ex = d / length

    if up is None:
        up = _GLOBAL_Y if abs(ex @ _GLOBAL_Z) > VERTICAL_LIMIT else _GLOBAL_Z
    up = np.asarray(up, dtype=float)
    z0 = up - (up @ ex) * ex
    nz = np.linalg.norm(z0)
    if nz < 1e-9:
        raise ValueError("'up' vector is parallel to the beam axis")
    z0 /= nz
    y0 = np.cross(z0, ex)

    c, s = np.cos(roll), np.sin(roll)
    ey = c * y0 + s * z0
    ez = -s * y0 + c * z0
    return np.vstack([ex, ey, ez]), length


def many_axes(starts, ends, rolls):
    """The axes of many members at once, from ``starts`` to ``ends`` (M, 3), turned by ``rolls``
    (radians), and their lengths: (M, 3, 3), each member's local x, y and z in its rows, and
    (M,). As local_axes with the 'up' that a project gives a member (Project.member_up): Z, or
    VERTICAL_UP for a near-vertical one."""
    along = np.asarray(ends, dtype=float) - np.asarray(starts, dtype=float)
    length = np.linalg.norm(along, axis=1)
    ex = along / np.where(length > 0, length, 1.0)[:, None]
    vertical = np.abs(along[:, 2]) > VERTICAL_LIMIT * length
    up = np.where(vertical[:, None], np.asarray(VERTICAL_UP, dtype=float), _GLOBAL_Z)
    z0 = up - np.einsum("ij,ij->i", up, ex)[:, None] * ex
    z0 /= np.linalg.norm(z0, axis=1)[:, None]
    y0 = np.cross(z0, ex)
    c, s = np.cos(rolls)[:, None], np.sin(rolls)[:, None]
    return np.stack([ex, c * y0 + s * z0, -s * y0 + c * z0], axis=1), length
