"""The solver for several load cases at once (flexus.fea.analyses.cases) and for the buckling of
combinations of them: what each combination gives matches a model that carries that combination's
loads, solved by itself."""

import numpy as np
import pytest

import golden
from conftest import straight_beam
from flexus.app import templates
from flexus.core import jobs
from flexus.core.model.project import LoadCase, MemberLoad, NodeLoad, SectionDef
from flexus.fea.analyses.buckling import solve_buckling_combinations
from flexus.fea.analyses.cases import FORCES, combined, solve_cases
from flexus.fea.mesh import build_mesh, with_loads
from flexus.io import native_json

#: A row to a load case and a column to a combination: each case alone, all of them, one as the
#: codes add them, one that leaves a case out, and one that takes a case the other way.
FACTORS = np.array([[1, 0, 0, 1, 1.35, 1.0, 0.9],
                    [0, 1, 0, 1, 1.5, 0.0, -1.2],
                    [0, 0, 1, 1, 0.9, 1.5, 0.3]], dtype=float)
CASES = (1, 2, 3)
V1 = ("portal_frame", "releases_and_moments", "shear_roll_inclined", "space_frame")


def three_cases(project, seed=5):
    """``project`` with its own loads in load case 1, its members' own weight in 2, and in 3 loads
    at random: at two of its nodes, and along every member, in its own axes or the global ones."""
    rng = np.random.default_rng(seed)
    project.self_weight = False
    project.add_load_case(LoadCase("Own weight", "dead", self_weight=True))
    nodes = [n for n in project.nodes if n not in project.supports][:2]
    project.add_load_case(LoadCase(
        "Anything", "wind",
        node_loads={n: NodeLoad(*rng.uniform(-5e3, 5e3, 6)) for n in nodes},
        member_loads={m: MemberLoad(*rng.uniform(-2e3, 2e3, 3),
                                    axes="local" if i % 2 else "global")
                      for i, m in enumerate(project.members)}))
    return project


def v1(name):
    return native_json.load(golden.V1_PROJECTS / f"{name}.json")


def angles():
    """A cantilever of an unequal angle, which bends about its principal axes, and a brace."""
    project = templates.cantilever()
    section = next(iter(project.sections))
    project.sections[section] = SectionDef("angle", {"h": 0.15, "b": 0.09, "t": 0.012,
                                                     "r1": 0.012, "r2": 0.006})
    project.settings.planar = False
    return project


PROJECTS = {**{name: (lambda name=name: v1(name)) for name in V1}, "angles": angles}


def solved(project):
    """The mesh with no loads, and its three load cases solved together."""
    bare = with_loads(project, build_mesh(project), {})
    return bare, solve_cases([with_loads(project, bare, {case: 1.0}).model for case in CASES])


def close(actual, wanted, scale):
    """The arrays are equal to within a rounding of ``scale``."""
    np.testing.assert_allclose(actual, wanted, rtol=0, atol=1e-8 * max(scale, 1e-300))


@pytest.mark.parametrize("name", PROJECTS)
def test_every_combination_matches_a_model_with_its_loads(name):
    project = three_cases(PROJECTS[name]())
    _, cases = solved(project)
    every = combined(cases, FACTORS)
    forces = cases.forces(slice(None), FACTORS, 5)
    high, low = cases.stresses(slice(None), forces)
    for k, column in enumerate(FACTORS.T):
        model = build_mesh(project, dict(zip(CASES, column, strict=True))).model
        alone = model.solve_static()
        assert cases.node_ids == alone.node_ids and cases.beam_ids == list(model.beams)
        size = np.abs(column)
        close(every.u[:, k], alone._u, (np.abs(cases.u).max(axis=0) @ size))
        close(every.reactions[:, k], np.concatenate(list(alone.reactions.values())),
              np.abs(cases.reactions).max(axis=0) @ size)
        scale = np.abs(cases.ends).max(axis=(0, 1)) @ size
        close(every.ends[:, :, k], [alone.end_forces(b) for b in cases.beam_ids], scale)
        close(every.axial[:, k], [alone.axial_force(b) for b in cases.beam_ids], scale)
        for i, beam in enumerate(cases.beam_ids):
            direct = alone.internal_forces(beam, 5)
            for force in FORCES:
                close(forces[force][i, :, k], direct[force], scale)
            s = model.beams[beam].section
            if s.cy is None or s.cz is None:
                assert np.isnan(high[i]).all() and np.isnan(low[i]).all()
                continue
            stress = alone.stresses(beam, 5)
            worst = scale * (1 / s.A + s.cy / s.Iz + s.cz / s.Iy)
            close(high[i, :, k], stress["sigma_max"], worst)
            close(low[i, :, k], stress["sigma_min"], worst)


def test_the_beams_can_be_taken_a_few_at_a_time():
    project = three_cases(v1("space_frame"))
    _, cases = solved(project)
    whole = cases.forces(slice(None), FACTORS, 3)
    some = cases.forces(slice(4, 9), FACTORS, 3)
    for force in FORCES:
        assert np.array_equal(whole[force][4:9], some[force])
    high, low = cases.stresses(slice(None), whole)
    assert np.array_equal(cases.stresses(slice(4, 9), some)[0], high[4:9])
    assert np.array_equal(cases.stresses(slice(4, 9), some)[1], low[4:9])


def test_a_mesh_with_other_loads_shares_the_rest():
    project = three_cases(v1("portal_frame"))
    mesh = build_mesh(project)
    before = {b: tuple(w) for b, w in mesh.model._beam_loads.items()}
    other = with_loads(project, mesh, {2: 1.5})
    assert other.factors == {2: 1.5} and mesh.factors == dict.fromkeys(CASES, 1.0)
    assert other.model.beams is mesh.model.beams and other.chains is mesh.chains
    assert {b: tuple(w) for b, w in mesh.model._beam_loads.items()} == before
    direct = build_mesh(project, {2: 1.5}).model
    assert other.model._beam_loads.keys() == direct._beam_loads.keys()
    for beam, load in direct._beam_loads.items():
        assert np.array_equal(other.model._beam_loads[beam], load)
    assert not other.model._nodal_loads and mesh.model._nodal_loads


@pytest.mark.parametrize("name", ["portal_frame", "column", "space_frame",
                                  "releases_and_moments"])
def test_the_buckling_of_every_combination_matches_a_model_with_its_loads(name):
    project = three_cases(v1(name))
    bare, cases = solved(project)
    found = list(solve_buckling_combinations(bare.model, cases, FACTORS, 3))
    assert len(found) == FACTORS.shape[1] and any(result is not None for result in found)
    for column, result in zip(FACTORS.T, found, strict=True):
        model = build_mesh(project, dict(zip(CASES, column, strict=True))).model
        try:
            direct = model.solve_buckling(3)
        except ValueError as exc:
            assert "no member is in compression" in str(exc) and result is None
            continue
        assert result.node_ids == direct.node_ids
        assert result.load_factors == pytest.approx(direct.load_factors, rel=1e-6)
        assert result.beam_ids == direct.beam_ids == list(model.beams)
        static = model.solve_static()
        forces = [static.axial_force(b) for b in model.beams]
        most = np.abs(forces).max()
        np.testing.assert_allclose(result.axial, forces, atol=1e-9 * most)
        np.testing.assert_allclose(direct.axial, forces, atol=1e-9 * most)
        lowest, second = direct.load_factors[:2]
        if second < lowest * (1 + 1e-6):  # as easily either way, so any mix of the two is a mode
            continue
        # each shape has its largest movement 1, up or down, and nothing says which
        first, same = result.shapes[:, 0], direct.shapes[:, 0]
        sign = 1 if np.abs(first - same).max() < np.abs(first + same).max() else -1
        assert np.abs(first - sign * same).max() < 1e-5
        assert result.end_beams == direct.end_beams
        assert bool(direct.end_beams) == (name == "releases_and_moments")
        ends, same = result.end_moves, direct.end_moves
        assert ends.shape == same.shape
        assert not ends.size or np.abs(ends[..., 0] - sign * same[..., 0]).max() < 1e-5


def test_a_combination_with_nothing_in_compression_has_no_buckling():
    project = v1("column")
    bare = with_loads(project, build_mesh(project), {})
    cases = solve_cases([with_loads(project, bare, {1: 1.0}).model])
    pushed, pulled, nothing = solve_buckling_combinations(
        bare.model, cases, np.array([[1.0, -1.0, 0.0]]), 1)
    assert pushed.load_factors[0] > 0 and pulled is None and nothing is None


def test_a_structure_that_cant_be_solved_is_refused_as_one_load_case_is():
    loose = straight_beam((0, 0, 0), (2.0, 0, 0), 1)
    turning = straight_beam((0, 0, 0), (2.0, 0, 0), 1)
    turning.fix(0, ("ux", "uy", "uz"))
    for model, words in ((loose, "model has no supports"),
                         (turning, "singular stiffness matrix")):
        model.add_load(1, fy=1.0)
        with pytest.raises(ValueError, match=words):
            model.solve_static()
        with pytest.raises(ValueError, match=words):
            solve_cases([model, model])


def test_solving_load_cases_can_be_cancelled():
    project = three_cases(v1("portal_frame"))
    bare = with_loads(project, build_mesh(project), {})
    models = [with_loads(project, bare, {case: 1.0}).model for case in CASES]

    class Stopped(jobs.Progress):
        def check(self):
            raise jobs.JobCancelled

    with jobs.running(Stopped()), pytest.raises(jobs.JobCancelled):
        solve_cases(models)
