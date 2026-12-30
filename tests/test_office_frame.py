"""The Office frame example: the frame in US sizes and units that the design's board of buckling
lengths to AISC 360 draws (MemberDesignAisc)."""

from collections import Counter

import numpy as np
import pytest

from flexus.app import design, envelopes, problems, reports, templates
from flexus.app.session import ProjectSession
from flexus.core import units
from flexus.core.model.project import StudyLoads
from flexus.core.sections import properties
from flexus.io import native_json

FOOT, KIP = 0.3048, 4448.2216152605
#: The girder that the board selects, the middle one of three pieces between two columns.
G2 = 21


@pytest.fixture(scope="module")
def project():
    return templates.EXAMPLES["Office frame"]()


@pytest.fixture(scope="module")
def solved(project):
    """Each combination for strength, with a buckling analysis of each."""
    return reports.analyze(project, static=True, modal=False, buckling=True,
                           loads=StudyLoads("envelope", "strength"))


@pytest.fixture
def in_its_units(project):
    units.use(project.units)
    yield
    units.use(None)


def test_it_is_the_frame_the_board_draws(project):
    assert (project.title, project.units.name) == ("Office frame", "US · kip, ft")
    assert (len(project.nodes), len(project.members), len(project.supports)) == (34, 56, 6)
    assert Counter(m.section for m in project.members.values()) == {
        "W18x35": 24, "W14x22": 14, "W10x49": 12, "HSS5x5x1/4": 6}
    assert {m.section: m.material for m in project.members.values()} == {
        "W18x35": "A992", "W14x22": "A992", "W10x49": "A992", "HSS5x5x1/4": "A500 Gr. C"}
    # Floor beams and braces are pinned at both ends, and the girders are rigid to the columns.
    assert {(m.section, m.releases) for m in project.members.values()} == {
        ("W18x35", "none"), ("W14x22", "both"), ("W10x49", "none"), ("HSS5x5x1/4", "both")}
    size = np.array(list(project.nodes.values())).max(axis=0) / FOOT
    assert size == pytest.approx([60, 24, 26])


def test_it_has_a_design_code_combinations_and_the_studies_of_its_own(project):
    assert project.design.code == "aisc-lrfd"
    assert [(c.name, c.kind) for c in project.load_cases.values()] == [
        ("Dead", "dead"), ("Live", "live"), ("Wind", "wind")]
    assert Counter(c.purpose for c in project.combinations.values()) == {"strength": 5,
                                                                         "service": 1}
    studies = ProjectSession(templates.office_frame()).project.studies.values()
    assert [(s.kind, s.name) for s in studies] == [("static", "Strength envelope"),
                                                   ("modal", "12 modes")]


def test_all_of_it_is_ready_to_check(project, in_its_units):
    assert [(need.text, need.ok) for need in design.needs(project)] == [
        ("56 members", True), ("56 members", True), ("56 members", True),
        ("5, from ASCE 7-22", True)]
    assert problems.collect(project) == []


def test_a_girder_piece_buckles_with_the_whole_span_up_and_down_but_not_sideways(project):
    """As the board has it for G2: 30.00 ft up and down, between the columns, which hold nodes 2
    and 4; and 10.00 ft sideways, between the floor beams at nodes 19 and 21."""
    found = design.lengths_of(project)
    down, sideways = found.run(G2, "y"), found.run(G2, "z")
    assert (down.length / FOOT, sideways.length / FOOT) == pytest.approx((30, 10))
    assert (round(down.slenderness), round(sideways.slenderness)) == (51, 98)
    assert found.nodes(G2, "y")[0] == 2 and found.nodes(G2, "y")[-1] == 4
    assert tuple(found.nodes(G2, "z")) == (19, 21)
    assert list(found.members(G2, "y")) == [20, 21, 22]


def test_the_slab_keeps_the_floor_beams_from_buckling_sideways(project):
    beams = {mid for mid, m in project.members.items() if m.section == "W14x22"}
    assert set(project.member_design) == beams
    assert {(d.length_y, d.length_z, d.length_lt) for d in project.member_design.values()} == {
        (None, 0.0, 0.0)}


def test_the_columns_bend_about_their_strong_axis_in_the_rigid_frames(project):
    column = next(mid for mid, m in project.members.items() if m.section == "W10x49")
    assert design.way(project, column, "y") == "along X"
    assert design.way(project, column, "z") == "along Y"


def test_a_floor_beam_carries_its_strip_of_floor(project, solved):
    """w L² / 8 in LRFD-2, 1.2 D + 1.6 L, for a strip 10 ft wide and the beam's own weight."""
    beam = next(mid for mid, m in project.members.items()
                if m.section == "W14x22" and project.nodes[m.start][0] == pytest.approx(10 * FOOT))
    own = properties(project.sections["W14x22"]).A * project.materials["A992"].rho * 9.80665
    w = 1.2 * (0.6 * KIP / FOOT + own) + 1.6 * 0.5 * KIP / FOOT
    static = envelopes.results_of(solved, 1).static
    assert solved.loads[1].name == "LRFD-2"
    assert np.abs(static.diagrams[beam]["My"]).max() == pytest.approx(w * (24 * FOOT) ** 2 / 8,
                                                                      rel=1e-3)


def test_it_stands_up_by_itself(solved):
    """The slabs that would tie its frames to one another aren't in the model, so each frame has
    braces of its own: without those of the middle one, it buckles at 0.2 of its loads."""
    lowest = [found.load_factors[0] for found in solved.buckling_envelope.found]
    assert min(lowest) == pytest.approx(3.17, abs=0.01)


def test_a_file_has_all_of_it(project):
    data = native_json.to_dict(project)
    assert native_json.to_dict(native_json.from_dict(data)) == data
