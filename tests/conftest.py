import numpy as np
import pytest

from frame3d import Material, Model, Section


def pytest_addoption(parser):
    parser.addoption("--update-golden", action="store_true",
                     help="rewrite the golden results in tests/data/golden from the code under "
                          "test. Only for a change meant to alter results, never in a Phase 0 "
                          "restructure; review the diff and note it in the CHANGELOG")


@pytest.fixture
def update_golden(request):
    return request.config.getoption("--update-golden")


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
