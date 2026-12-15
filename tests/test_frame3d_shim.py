"""Scripts written for frame3d keep working, with warnings, while they move to flexus."""

import importlib
import os
import sys
import warnings

import pytest

import flexus
from flexus._compat import FlexusDeprecationWarning


@pytest.fixture
def frame3d(monkeypatch):
    """frame3d imported as if for the first time, since only the first import warns."""
    for name in [n for n in sys.modules if n == "frame3d" or n.startswith("frame3d.")]:
        monkeypatch.delitem(sys.modules, name)
    with pytest.warns(FlexusDeprecationWarning, match="import flexus") as record:
        import frame3d as module  # an import statement, as in a script
    # The warning points at the line that imports it. The same file, not the same string:
    # pytest's cached bytecode keeps the drive letter's case from the run that wrote it.
    assert os.path.samefile(record[0].filename, __file__)
    return module


def test_frame3d_is_flexus_under_its_old_name(frame3d):
    assert frame3d.__all__ == flexus.__all__
    for name in flexus.__all__:
        assert getattr(frame3d, name) is getattr(flexus, name)
    for name in ("model", "elements", "properties"):
        old = importlib.import_module(f"frame3d.{name}")
        assert old is importlib.import_module(f"flexus.{name}")


def test_the_old_import_styles_still_work(frame3d):
    from frame3d import Material, Model, Section
    with pytest.warns(FlexusDeprecationWarning, match="from flexus.core.dofs import DOF_NAMES"):
        from frame3d.elements import DOF_NAMES
    with pytest.warns(FlexusDeprecationWarning, match="from flexus import StaticResult"):
        from frame3d.model import StaticResult

    assert (Material, Model, Section) == (flexus.Material, flexus.Model, flexus.Section)
    assert DOF_NAMES is importlib.import_module("flexus.core.dofs").DOF_NAMES
    assert StaticResult is flexus.StaticResult


def test_a_frame3d_script_still_solves(frame3d):
    """A cantilever written against frame3d 0.2's modules, end to end."""
    with pytest.warns(FlexusDeprecationWarning):
        from frame3d.model import Model
        from frame3d.properties import Material, Section
    E, L, P, I = 200e9, 2.0, 1000.0, 8e-6
    m = Model()
    m.add_node(1, (0.0, 0.0, 0.0))
    m.add_node(2, (L, 0.0, 0.0))
    m.add_beam(1, 1, 2, Material(E=E, G=80e9), Section(A=1e-3, Iy=I, Iz=I, J=2 * I))
    m.fix(1)
    m.add_load(2, fz=-P)
    assert m.solve_static().u(2, "uz") == pytest.approx(-P * L**3 / (3 * E * I), rel=1e-12)


def test_the_warning_is_flexus_own():
    assert issubclass(FlexusDeprecationWarning, DeprecationWarning)
    assert flexus.FlexusDeprecationWarning is FlexusDeprecationWarning


def test_the_old_app_package_is_gone(frame3d):
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("frame3d.gui")  # it was never released, so it has no alias


def test_an_import_refused_by_a_warnings_filter_leaves_no_old_names(monkeypatch):
    for name in [n for n in sys.modules if n == "frame3d" or n.startswith("frame3d.")]:
        monkeypatch.delitem(sys.modules, name)
    with warnings.catch_warnings():
        warnings.simplefilter("error", FlexusDeprecationWarning)
        with pytest.raises(FlexusDeprecationWarning):
            import frame3d  # noqa: F401
    assert not [n for n in sys.modules if n == "frame3d" or n.startswith("frame3d.")]
