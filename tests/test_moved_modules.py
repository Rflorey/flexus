"""The old module paths flexus.model, flexus.elements and flexus.properties still work.

Their contents moved into flexus.core and flexus.fea. Getting a name from an old
module warns, names the import to use now, and gives the very object from the new
home, so old scripts and results pickled by frame3d 0.2 keep working.
"""

import importlib
import json
import os
import pickle
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

import flexus
from flexus import FlexusDeprecationWarning, Material, Model, Section

BEAM = "flexus.fea.elements.beam"
#: Every public name the old modules had in frame3d 0.2, and where to import it now.
MOVED = {
    "flexus.model": {
        **dict.fromkeys(["BucklingResult", "Material", "Model", "ModalResult", "Section",
                         "StaticResult"], "flexus"),
        "Beam": "flexus.fea",
        "DOF_NAMES": "flexus.core.dofs",
    },
    "flexus.elements": {
        **dict.fromkeys(["condense", "geometric_stiffness", "local_mass", "local_stiffness",
                         "release_indices", "transformation", "uniform_load_vector"], BEAM),
        "DOF_NAMES": "flexus.core.dofs",
        "local_axes": "flexus.core.geometry",
    },
    "flexus.properties": dict.fromkeys(["Material", "Section"], "flexus"),
}
NAMES = [(old, name, home) for old, names in MOVED.items() for name, home in names.items()]
#: What ``from <old module> import *`` gave in frame3d 0.2, less what those modules had
#: imported themselves: np, math, dataclass and the annotations feature.
STAR = {
    "flexus.model": {"BucklingResult", "Material", "Model", "ModalResult", "Section",
                     "StaticResult"},
    "flexus.elements": set(MOVED["flexus.elements"]),
    "flexus.properties": {"Material", "Section"},
}


@pytest.mark.parametrize("old, name, home", NAMES, ids=lambda v: v.rpartition(".")[2])
def test_an_old_name_warns_and_gives_the_moved_object(old, name, home):
    module = importlib.import_module(old)
    with pytest.warns(FlexusDeprecationWarning) as record:
        value = getattr(module, name)
    assert value is getattr(importlib.import_module(home), name)
    assert len(record) == 1
    assert f"use 'from {home} import {name}'" in str(record[0].message)
    assert f"({old.replace('flexus', 'frame3d')} in frame3d 0.2)" in str(record[0].message)
    # It points at the line that used the old name (the same file: see test_frame3d_shim).
    assert os.path.samefile(record[0].filename, __file__)


@pytest.mark.parametrize("old", MOVED)
def test_the_old_modules_list_and_star_import_their_names(old):
    module = importlib.import_module(old)
    assert set(MOVED[old]) <= set(dir(module))
    assert set(module.__all__) == STAR[old]
    namespace = {}
    with pytest.warns(FlexusDeprecationWarning):
        exec(f"from {old} import *", namespace)
    assert {n for n in namespace if not n.startswith("__")} == STAR[old]
    for name in STAR[old]:
        assert namespace[name] is getattr(importlib.import_module(MOVED[old][name]), name)


@pytest.mark.parametrize("old", MOVED)
def test_other_names_are_missing_without_a_warning(old):
    module = importlib.import_module(old)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for name in ("no_such_name", "_DENSE_LIMIT", "_positive", "np", "moved_names"):
            with pytest.raises(AttributeError, match=name):
                getattr(module, name)


def test_the_old_paths_work_as_attributes_of_flexus():
    """``import flexus`` then ``flexus.elements.local_axes``, as a frame3d script does once
    it is renamed. A fresh Python, since importing an old module anywhere in this test
    run makes it an attribute of flexus anyway."""
    code = """if True:
        import json, sys, warnings
        import flexus
        old_paths = ("flexus.model", "flexus.elements", "flexus.properties")
        out = {"loaded by import flexus": [n for n in sys.modules if n in old_paths]}
        for old, name, home in json.loads(sys.argv[1]):
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                value = getattr(getattr(flexus, old.rpartition(".")[2]), name)
            out[old] = [value is getattr(__import__(home, fromlist=["_"]), name),
                        [w.category.__name__ for w in caught]]
        print(json.dumps(out))
    """
    first = [(old, *next(iter(names.items()))) for old, names in MOVED.items()]
    src = str(Path(flexus.__file__).resolve().parents[1])
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([src, os.environ.get("PYTHONPATH", "")]))
    run = subprocess.run([sys.executable, "-c", code, json.dumps(first)], capture_output=True,
                         text=True, env=env, timeout=120)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out.pop("loaded by import flexus") == []
    assert out == {old: [True, ["FlexusDeprecationWarning"]] for old in MOVED}


def pickled_as_in(paths, obj):
    """``obj`` pickled as if its classes still lived at ``paths`` (class -> old module)."""
    data = pickle.dumps(obj, protocol=2)  # protocol 2 names each class in plain text
    for cls, old in paths.items():
        new = f"c{cls.__module__}\n{cls.__qualname__}\n".encode()
        assert new in data, f"{cls.__qualname__} isn't in the pickle"
        data = data.replace(new, f"c{old}\n{cls.__qualname__}\n".encode())
    return data


@pytest.mark.parametrize("package", ["frame3d", "flexus"])
def test_models_and_results_pickled_under_the_old_paths_load(package):
    m = Model()
    m.add_node(1, (0.0, 0.0, 0.0))
    m.add_node(2, (0.0, 0.0, 3.0))
    m.add_beam(1, 1, 2, Material.isotropic(200e9, 0.3, 7850.0), Section.rectangle(0.1, 0.2))
    m.fix(1)
    m.add_load(2, fx=1e3, fz=-1e4)
    static, modal = m.solve_static(), m.solve_modal(2)
    beam = type(m.beams[1])
    data = pickled_as_in({Model: f"{package}.model", beam: f"{package}.model",
                          type(static): f"{package}.model", type(modal): f"{package}.model",
                          Material: f"{package}.properties", Section: f"{package}.properties"},
                         (static, modal))
    with pytest.warns(FlexusDeprecationWarning):
        static2, modal2 = pickle.loads(data)
    assert type(static2) is flexus.StaticResult and type(modal2) is flexus.ModalResult
    assert type(static2._model) is Model and type(static2._model.beams[1]) is beam
    assert static2.u(2, "ux") == static.u(2, "ux")
    assert static2.axial_force(1) == static.axial_force(1)
    assert list(modal2.frequencies) == list(modal.frequencies)
