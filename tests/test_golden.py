"""Results must match the golden files, which an earlier, trusted version wrote.

tests/golden.py says what is stored and how it is compared. After an intended
change in results (never in a Phase 0 restructure), run ``pytest --update-golden``,
review the diff, and say in the CHANGELOG what changed and why.
"""

import hashlib
import json
from collections import Counter

import golden
import pytest
import scipy.sparse.linalg as spla

from flexus.core import linalg
from flexus.core.sections import properties
from flexus.app import templates
from flexus.io import native_json

CASES = golden.cases()
V1_FILES = sorted(golden.V1_PROJECTS.glob("*.json"))

#: SHA-256 of each v1 project file, with CRLF read as LF. These files are what frame3d
#: 0.2.0 saved; they must never change, whatever a later search-and-replace touches.
V1_SHA256 = {
    "cantilever": "65efd5f37c22c2d7a4fa5cc9eb5447934e5cfb3cd26a19a4994496c5ccd91f2b",
    "column": "947210b4803d9be22d3dc56ae8e8fcac789b43da7ddf0ea6b812b421bf376ef0",
    "portal_frame": "ee0f5607e4716440f46363d24b974e84979a4cf3a2b9f3d465c74dea4a7eab9e",
    "releases_and_moments": "b43f49e6e8d90ba2a84f749d0258b896830437d9e7235be65a624fc8da4d8560",
    "shear_roll_inclined": "e5bd0b621f9a65ee64eb316ec65b8b1a018268af5004cd3e7e72db7215c34882",
    "simply_supported": "2488768fd6856ee8906ad3b68fdcd7e210277e02cf1fae771c05fbca3dd82510",
    "space_frame": "d7cc84440b3cff58fb57d53b3b003448fa886dde9c6fafba11fb86e93e7e6d2f",
}

pytestmark = pytest.mark.golden


def as_saved_today(v1_text):
    """The text the current version writes when it saves the project in a v1 file.

    Since the rename to Flexus that is the file with the new format ID, and since U7 (file
    version 2) the studies a version 1 file stands for: Static "All loads", Modal "<n> modes"
    and Buckling "All loads", from its settings; since X1 (file version 4) the number is 4,
    with nothing else different for these sections; and since S1 (file version 5) the loads and
    the self-weight are a load case's, "Load case 1", all of which its static and buckling
    studies apply; and since S2 (file version 6) the number is 6, with nothing else different
    without a design code. Change this function when the format changes again, never the v1
    files.
    """
    data = json.loads(v1_text)
    data["format"], data["version"] = "flexus-project", 6
    # since U8b (file version 3) the old note on the units is base_units, and units is the
    # project's: SI · kN, m, as a version 1 file shows
    shown = {}
    for key, value in data.items():
        if key == "units":
            shown["base_units"], shown["units"] = value, "SI · kN, m"
        else:
            shown[key] = value
    data = shown
    settings = data["settings"]
    each = settings["elements_per_member"]
    modes = settings["modes"]
    data["load_cases"] = [
        {"id": 1, "name": "Load case 1", "kind": "other", "self_weight": settings.pop(
            "self_weight"), "node_loads": data.pop("node_loads"),
         "member_loads": data.pop("member_loads")}]
    data["combinations"] = []
    data["studies"] = [
        {"id": 1, "name": "All loads", "kind": "static", "elements_per_member": each,
         "loads": "all"},
        {"id": 2, "name": f"{modes} mode{'' if modes == 1 else 's'}", "kind": "modal",
         "elements_per_member": each, "modes": modes},
        {"id": 3, "name": "All loads", "kind": "buckling", "elements_per_member": each,
         "buckling_modes": settings["buckling_modes"], "loads": "all"}]
    return json.dumps(data, indent=2)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_results_match_the_golden_files(case, update_golden):
    solved = case.run()
    if update_golden and golden.write(case, solved):
        golden.REWRITTEN.append(golden.path_for(case).name)
    used = golden.USED.setdefault(case.name, {})
    problems = golden.compare(golden.read(case), solved, used=used)
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_sparse_solvers_match_the_golden_files(case, monkeypatch):
    """Above a size limit the eigen solves and the stability check go sparse. Force that,
    and count the sparse calls, so a moved limit can't quietly leave them dense."""
    calls = Counter()

    def counted(name, real):
        def spy(*args, **kwargs):
            calls[name] += 1
            return real(*args, **kwargs)
        return spy

    for owner, name in ((spla, "eigsh"), (linalg, "_largest_sparse"), (spla, "splu")):
        monkeypatch.setattr(owner, name, counted(name, getattr(owner, name)))
    monkeypatch.setattr(linalg, "DENSE_LIMIT", 0)
    stored = golden.read(case)
    used = golden.USED.setdefault(f"{case.name} (sparse)", {})
    problems = golden.compare(stored, case.run(), used=used)
    assert not problems, "\n".join(problems)
    for kind, solver in (("modal", "eigsh"), ("buckling", "_largest_sparse")):
        assert calls[solver] >= (kind in stored["modes"]), f"the {kind} solve didn't go sparse"
    if case.kind == "project":
        assert calls["splu"] >= 1, "the stability check didn't go sparse"


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_golden_files_could_be_written_again(case, tmp_path, monkeypatch):
    """The code that writes golden files runs only with --update-golden. Run it here too, into
    a scratch folder, so it can't break unnoticed: it must lay the file out as stored, write
    a file that reads back and matches, and rewrite nothing when no result has changed."""
    solved, stored = case.run(), golden.read(case)
    problems = golden.layout_problems(stored, golden.golden_dict(case, solved))
    assert not problems, "\n".join(problems)
    monkeypatch.setattr(golden, "GOLDEN", tmp_path)
    assert golden.write(case, solved)
    assert not golden.compare(golden.read(case), solved)
    golden.path_for(case).write_text(json.dumps(stored), encoding="utf-8")
    assert not golden.write(case, solved), "a rewrite would change a file whose results match"


def test_the_eigen_tolerances_stay_tight():
    """A model with much shorter elements than the rest, or a near-mechanism, gets loose
    eigen tolerances and so checks little. Keep every case's frequencies and load factors
    to 1e-6 and its mode shapes to 1e-5."""
    for case in CASES:
        for name, block in golden.read(case)["modes"].items():
            assert max(block["value_rtol"]) <= 1e-6, f"{case.name} {name} values"
            assert max(group["tol"] for group in block["groups"]) <= 1e-5, f"{case.name} {name}"


def test_every_case_has_a_golden_file_and_every_file_a_case():
    names = {case.name for case in CASES}
    assert {path.stem for path in golden.GOLDEN.glob("*.json")} == names
    assert {path.stem for path in V1_FILES} == set(V1_SHA256)


@pytest.mark.parametrize("path", V1_FILES, ids=lambda p: p.stem)
def test_v1_files_are_unchanged(path):
    text = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(text).hexdigest() == V1_SHA256[path.stem]
    data = json.loads(text)
    assert (data["format"], data["version"]) == ("frame3d-project", 1)


@pytest.mark.parametrize("path", V1_FILES, ids=lambda p: p.stem)
def test_v1_files_open_and_save_unchanged(path, tmp_path):
    copy = tmp_path / path.name
    native_json.save(native_json.load(path), copy)
    saved = copy.read_text(encoding="utf-8")
    expected = as_saved_today(path.read_text(encoding="utf-8"))
    assert json.loads(saved) == json.loads(expected)  # a readable diff of the values first
    assert saved == expected                          # then the layout, character for character


@pytest.mark.parametrize("build", [templates.EXAMPLES[name] for name in templates.FIRST_EXAMPLES],
                         ids=lambda f: f.__name__)
def test_the_examples_are_the_golden_v1_files(build):
    """The first examples are the v1 files, but for their IPE 300 and HEB 200, which were
    typed-in properties and since X1 are the EN 10365 catalogue's sizes, of the same names,
    whose worked-out properties are the typed-in ones to their four figures (J, by EN's
    formula, to 0.5 %)."""
    path = golden.V1_PROJECTS / f"{build.__name__}.json"
    saved = json.loads(as_saved_today(path.read_text(encoding="utf-8")))
    example = build()
    data = native_json.to_dict(example)
    typed = {item["name"]: item for item in saved.pop("sections")}
    made = {item["name"]: item for item in data.pop("sections")}
    assert data == saved and list(made) == list(typed)
    for name, item in made.items():
        if item.get("size") is None:
            assert item == typed[name]
            continue
        assert (item["size"], typed[name]["shape"]) == (name, "general")
        worked = properties(example.sections[name])
        assert (worked.A, worked.Iy, worked.Iz) == pytest.approx(
            (typed[name]["A"], typed[name]["Iy"], typed[name]["Iz"]), rel=5e-4)
        assert worked.It == pytest.approx(typed[name]["J"], rel=5e-3)
        assert (worked.cy, worked.cz) == pytest.approx((typed[name]["cy"], typed[name]["cz"]))
