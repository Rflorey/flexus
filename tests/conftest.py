import builtins
import collections
import os
import sys
from importlib.util import find_spec

import numpy as np
import pytest

from flexus import Material, Model, Section

# The tests choose the desktop app themselves. FLEXUS_GUI, which someone trying the new app
# may have set to qt, would otherwise open the new app where a test means the classic one.
os.environ.pop("FLEXUS_GUI", None)

if find_spec("PySide6") is not None:
    # The new desktop app's tests, in tests/gui_qt, run on Qt's offscreen platform, so no
    # window appears and none needs a display. This runs before pytest-qt makes its
    # QApplication and before any test imports Qt. QT_QPA_PLATFORM=windows (or xcb) shows
    # the windows instead.
    os.environ.setdefault("PYTEST_QT_API", "pyside6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    # pyvistaqt reaches Qt through qtpy, which would take PyQt5 first if it is installed.
    os.environ["QT_API"] = "pyside6"
    if os.environ["QT_QPA_PLATFORM"] == "offscreen":
        # The offscreen platform has no OpenGL for the interactive 3D view, so the app's
        # windows here show their 3D view as pictures, which VTK draws off screen by itself.
        os.environ.setdefault("FLEXUS_VIEWPORT", "image")
    if sys.platform == "win32" and os.environ["QT_QPA_PLATFORM"] == "offscreen":
        # Windows' offscreen platform finds no fonts unless told where they are, and then
        # draws text as boxes.
        os.environ.setdefault("QT_QPA_FONTDIR",
                              os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
        if os.environ.get("FLEXUS_TEST_OPENGL_DIR"):
            # CI's Windows runners have no GPU. The workflow puts the Mesa software OpenGL
            # that PySide6 ships in this folder, as opengl32.dll, and VTK takes it ahead of
            # the system's when pyvista.plotting loads, for the pictures drawn in this
            # process, and for VTK's test picture, which gl.vtk_problem() has a child
            # process draw with the library this one loaded. The interactive view's test
            # runs in a child too, where Qt loads the system's.
            _software_opengl = os.add_dll_directory(os.environ["FLEXUS_TEST_OPENGL_DIR"])


@pytest.fixture(autouse=True)
def _metric_units():
    """Each test starts, and leaves the next one, in the metric default: a window puts its
    project's units in use (flexus.core.units.use), which is a global."""
    from flexus.core import units

    units.use()
    yield
    units.use()


def pytest_addoption(parser):
    parser.addoption("--update-golden", action="store_true",
                     help="rewrite the golden results in tests/data/golden from the code under "
                          "test. Only for a change meant to alter results, never in a Phase 0 "
                          "restructure; review the diff and note it in the CHANGELOG")


def pytest_collection_modifyitems(config, items):
    """Keep one part of the suite when FLEXUS_TEST_PART is "k/n" (as CI sets it).

    Each part runs whole files, and every file runs in exactly one part. The files are
    shared out so the parts take about as long as each other: the heaviest file first, each
    to the part with the least so far, where a test in tests/gui_qt counts as ten others
    (a window test takes roughly ten times as long). Dealing the files out in name order
    instead left one part three times as long as the other once the window tests grew.
    """
    part = os.environ.get("FLEXUS_TEST_PART")
    if not part:
        return
    k, n = (int(text) for text in part.split("/"))
    if not 1 <= k <= n:
        raise pytest.UsageError(f"FLEXUS_TEST_PART must be k/n with 1 <= k <= n, not {part!r}")
    weight = collections.Counter(
        item.path for item in items for _ in range(10 if "gui_qt" in item.path.parts else 1))
    load = [0] * n
    mine = set()
    for path in sorted(weight, key=lambda path: (-weight[path], str(path))):
        lightest = load.index(min(load))
        load[lightest] += weight[path]
        if lightest == k - 1:
            mine.add(path)
    kept = [item for item in items if item.path in mine]
    dropped = [item for item in items if item.path not in mine]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = kept


@pytest.fixture
def update_golden(request):
    return request.config.getoption("--update-golden")


@pytest.fixture
def broken_matplotlib(monkeypatch):
    """``import matplotlib`` fails as it does when matplotlib is installed but something it
    needs won't load: with an ImportError that names a module of matplotlib's own."""
    real_import = builtins.__import__

    def broken(name, *args, **kwargs):
        if name == "matplotlib":
            raise ImportError("DLL load failed while importing _c_internal_utils",
                              name="matplotlib._c_internal_utils")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", broken)


def pytest_report_header(config):
    """Library versions and BLAS, since golden results depend on them at round-off level."""
    import scipy

    lines = [f"numpy {np.__version__}, scipy {scipy.__version__}"]
    try:
        from threadpoolctl import threadpool_info
    except ImportError:
        return lines
    return lines + sorted({f"{i.get('internal_api')} {i.get('version')}, {i.get('architecture')}, "
                           f"{i.get('num_threads')} threads" for i in threadpool_info()})


def pytest_terminal_summary(terminalreporter):
    """How close the golden comparisons came to their tolerances, and any files rewritten."""
    golden = __import__("sys").modules.get("golden")
    if golden is None or not golden.USED:
        return
    worst = max(((ratio, case, item) for case, used in golden.USED.items()
                 for item, ratio in used.items()), default=None)
    if worst:
        terminalreporter.write_line(f"golden files: the closest comparison used {worst[0]:.2g} "
                                    f"of its tolerance ({worst[1]}: {worst[2]})")
    if golden.REWRITTEN:
        terminalreporter.write_line(f"golden files rewritten: {', '.join(golden.REWRITTEN)}")

# Steel-like values in SI units. Any consistent unit system gives the same ratios.
E, NU, RHO = 200e9, 0.3, 7850.0
G = E / (2 * (1 + NU))
MAT = Material(E=E, G=G, rho=RHO)

# Rectangular 0.1 x 0.2 m section (width B along local y, depth H along local z),
# deliberately unsymmetric: Iy (strong, about local y) is 4x Iz (weak, about local z).
B, H = 0.1, 0.2
SEC = Section(A=B * H, Iy=B * H**3 / 12, Iz=H * B**3 / 12, J=0.229 * H * B**3)


def straight_beam(p1, p2, n_elem, section=SEC, material=MAT, roll=0.0, up=None):
    """A straight member split into n_elem equal elements; nodes are 0..n_elem."""
    m = Model()
    p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
    for i in range(n_elem + 1):
        m.add_node(i, p1 + (p2 - p1) * i / n_elem)
    for i in range(n_elem):
        m.add_beam(i, i, i + 1, material, section, roll=roll, up=up)
    return m


@pytest.fixture
def mat():
    return MAT


@pytest.fixture
def sec():
    return SEC
