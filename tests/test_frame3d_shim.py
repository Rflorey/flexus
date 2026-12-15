"""Scripts written for frame3d keep working, with a warning, while they move to flexus."""

import importlib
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
