"""Scripts written for frame3d keep working, with a warning, while they move to flexus."""

import importlib
import sys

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
    assert record[0].filename == __file__  # the warning points at the line that imports it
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
    from frame3d.elements import DOF_NAMES
    from frame3d.model import StaticResult

    assert (Material, Model, Section) == (flexus.Material, flexus.Model, flexus.Section)
    assert DOF_NAMES == flexus.elements.DOF_NAMES
    assert StaticResult is flexus.model.StaticResult


def test_setting_something_on_an_old_module_sets_it_on_the_new(frame3d, monkeypatch):
    # The same module object, so patching frame3d.model reaches the code that runs.
    monkeypatch.setattr(sys.modules["frame3d.model"], "_DENSE_LIMIT", 7)
    assert flexus.model._DENSE_LIMIT == 7


def test_the_warning_is_flexus_own():
    assert issubclass(FlexusDeprecationWarning, DeprecationWarning)
