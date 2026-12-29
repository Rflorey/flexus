"""U8b: the units a project is shown in: every factor exact, the four systems, the samples the
Units mockup prints, a project's units in its file (version 3), and the portal frame's results
reading the same in every system."""

import json

import numpy as np
import pytest

from flexus.app import reports, templates
from flexus.core import units
from flexus.core.model.project import Project, ProjectError
from flexus.io import native_json
from old_files import as_version

SAMPLES = {
    "SI · kN, m": (("length", 36.0, "36", "m"), ("force", 412.6e3, "412.6", "kN"),
                   ("moment", 18.4e3, "18.4", "kN·m"), ("stress", 355e6, "355", "MPa")),
    "SI · N, mm": (("length", 36.0, "36000", "mm"), ("force", 412.6e3, "412600", "N"),
                   ("stress", 355e6, "355", "N/mm²")),
    "US · kip, ft": (("length", 36.0, "118.1", "ft"), ("force", 412.6e3, "92.76", "kip"),
                     ("moment", 18.4e3, "13.57", "kip·ft"), ("stress", 355e6, "51.49", "ksi")),
    "US · kip, in": (("length", 36.0, "1417", "in"), ("moment", 18.4e3, "162.9", "kip·in")),
}


@pytest.mark.parametrize(("quantity", "label"), [(q, u) for q, t in units.UNIT_TABLE.items()
                                                 for u in t])
def test_every_factor_round_trips_exactly(quantity, label):
    factor = units.factor(quantity, label)
    for value in (1e-9, 0.37, 1.0, 12345.678, 3.3e9):
        shown = value / factor
        assert abs(shown * factor - value) <= 1e-12 * abs(value)
    units.use(units.Units.of({quantity: label}))
    assert abs(units.to_si(quantity, units.to_display(quantity, 7.25)) - 7.25) <= 1e-12 * 7.25


def test_the_imperial_factors_are_the_exact_definitions():
    assert units.factor("length", "ft") == 0.3048 and units.factor("length", "in") == 0.0254
    assert units.LBF == pytest.approx(4.4482216152605, rel=1e-15)
    assert units.factor("force", "kip") == pytest.approx(1000 * 4.4482216152605, rel=1e-14)
    assert units.factor("density", "lb/ft³") == pytest.approx(0.45359237 / 0.3048 ** 3, rel=1e-15)
    assert units.factor("rotation", "°") == pytest.approx(np.pi / 180, rel=1e-15)
    assert units.factor("stress", "ksi") == pytest.approx(6.894757293168361e6, rel=1e-12)
    assert units.factor("inertia", "×10⁶ mm⁴") == 1e-6  # as the metric default always was


@pytest.mark.parametrize("system", list(SAMPLES))
def test_the_mockups_samples(system):
    units.use(system)
    for quantity, value, text, label in SAMPLES[system]:
        assert units.unit(quantity) == label
        assert units.fmt_display(quantity, value) == text, (system, quantity)


def test_typing_10_in_feet_makes_3_048_m():
    units.use("US · kip, ft")
    assert units.to_si("length", units.parse("10", "X")) == pytest.approx(3.048, rel=1e-14)


def test_the_four_systems_and_custom():
    names = list(units.SYSTEMS)
    assert names == ["SI · kN, m", "SI · N, mm", "US · kip, ft", "US · kip, in"]
    assert [units.SYSTEMS[n].shorthand for n in names] == ["m · kN · s", "mm · N · s",
                                                           "ft · kip · s", "in · kip · s"]
    custom = units.SYSTEMS["US · kip, in"].with_unit("length", "ft")
    assert custom.system is None and custom.name == "Custom units"
    assert custom.with_unit("length", "in").name == "US · kip, in"
    assert units.Units.from_json(custom.to_json()) == custom
    with pytest.raises(ValueError):
        units.Units.of({"length": "furlong"})
    with pytest.raises(ValueError):
        units.Units.from_json("SI")


def test_the_default_is_metric_until_something_uses_another():
    assert units.current() == units.DEFAULT
    assert (units.unit("length"), units.unit("force"), units.unit("stress")) == ("m", "kN", "MPa")
    units.use("US · kip, ft")
    units.use(None)
    assert units.unit("force") == "kN"


def test_a_project_holds_its_units_and_the_file_keeps_them():
    project = templates.blank()
    assert project.units == units.DEFAULT
    project.units = units.SYSTEMS["US · kip, ft"]
    data = native_json.to_dict(project)
    assert data["version"] == native_json.FILE_VERSION and data["units"] == "US · kip, ft"
    assert native_json.from_dict(json.loads(json.dumps(data))).units.name == "US · kip, ft"
    project.units = project.units.with_unit("stress", "psi")
    again = native_json.from_dict(json.loads(json.dumps(native_json.to_dict(project))))
    assert again.units == project.units and again.units.system is None


@pytest.mark.parametrize("version", [1, 2])
def test_earlier_files_open_in_si_kn_m(version):
    data = as_version(native_json.to_dict(templates.blank()), version)
    assert data["units"] == "SI: m, N, Pa, kg; member roll in degrees"  # what they said then
    assert native_json.from_dict(data).units == units.DEFAULT


def test_a_newer_file_is_refused_and_a_bad_units_entry_says_so():
    data = native_json.to_dict(templates.blank())
    data["version"] += 1
    with pytest.raises(ProjectError, match="newer version"):
        native_json.from_dict(data)
    data["version"], data["units"] = native_json.FILE_VERSION, "cubits"
    with pytest.raises(ProjectError, match="cubits"):
        native_json.from_dict(data)


def test_the_files_stay_si_whatever_the_units():
    a, b = templates.EXAMPLES["Portal frame (2D)"](), templates.EXAMPLES["Portal frame (2D)"]()
    b.units = units.SYSTEMS["US · kip, in"]
    da, db = native_json.to_dict(a), native_json.to_dict(b)
    assert {k: v for k, v in da.items() if k != "units"} == {k: v for k, v in db.items()
                                                             if k != "units"}


def test_the_portal_frames_results_read_the_same_in_every_system():
    project = templates.EXAMPLES["Portal frame (2D)"]()
    results = reports.analyze(project, modal=False, buckling=False)
    reference = None
    for name, system in units.SYSTEMS.items():
        units.use(system)
        tables = {t.title: t for t in reports.tables(results, project)}
        reactions = tables["Reactions"]
        total = [row for row in reactions.rows if row[0] == "Total"][0]
        si = [units.to_si("force", v) for v in total[1:4]]
        if reference is None:
            reference = si
        assert si == pytest.approx(reference, rel=1e-9, abs=1e-6), name
        assert f"Fx ({units.unit('force')})" in reactions.columns


# ---- the survivors of the planted bugs ---------------------------------------------------------

@pytest.mark.parametrize(("quantity", "label", "factor"), [
    ("area", "in²", 0.0254 ** 2), ("area", "cm²", 1e-4), ("inertia", "cm⁴", 1e-8),
    ("inertia", "in⁴", 0.0254 ** 4), ("inertia", "mm⁴", 1e-12), ("density", "t/m³", 1e3),
    ("line_load", "N/mm", 1e3), ("stress", "kPa", 1e3), ("modulus", "N/mm²", 1e6),
    ("moment", "N·mm", 1e-3), ("rotation", "mrad", 1e-3), ("disp", "ft", 0.3048)])
def test_the_other_factors_too(quantity, label, factor):
    assert units.factor(quantity, label) == pytest.approx(factor, rel=1e-14)


def test_the_systems_name_the_line_loads_and_rotations_they_should():
    assert units.SYSTEMS["US · kip, in"].label("line_load") == "kip/in"
    assert units.SYSTEMS["US · kip, ft"].label("line_load") == "kip/ft"
    assert units.SYSTEMS["SI · N, mm"].label("line_load") == "N/mm"
    assert units.OPTIONS["rotation"] == ("rad", "mrad", "°")
    assert units.OPTIONS["length"] == ("m", "mm", "cm", "ft", "in")


def test_unknown_quantities_are_refused_and_conversion_goes_the_right_way():
    with pytest.raises(ValueError, match="quantity"):
        units.Units.of({"wavelength": "m"})
    assert units.convert("length", 1.0, "ft", "in") == pytest.approx(12.0, rel=1e-14)
    assert units.convert("length", 1.0, "m", "mm") == pytest.approx(1000.0)


def test_the_default_unit_is_the_metric_one_whatever_is_in_use():
    units.use("US · kip, ft")
    assert units.default_unit("length") == "m" and units.default_unit("force") == "kN"
    assert units.unit("length") == "ft"


def test_a_tables_heading_follows_the_unit_in_use():
    from flexus.app import tables

    column = next(c for spec in tables.SPECS if spec.name == "nodes"
                  for c in spec.columns if c.key == "x")
    assert column.heading == "X (m)"
    units.use("US · kip, ft")
    assert column.heading == "X (ft)" and column.header == "X (m)"


def test_a_projects_section_sizes_follow_the_dimension_unit():
    from flexus.core.model.project import SectionDef

    section = SectionDef("rectangle", {"b": 0.1, "h": 0.2})
    assert section.size_text() == "100 × 200 mm"
    units.use("US · kip, in")
    assert section.size_text().endswith(" in") and "mm" not in section.size_text()


def test_the_dimensions_of_a_model_and_their_one_percent_rule():
    from flexus.app import dimensions
    from flexus.core.model.project import Project

    project = Project()
    for nid, xyz in enumerate([(0, 0, 0), (100, 0, 0), (0, 1, 0), (0, 0, 0.5)], 1):
        project.nodes[nid] = tuple(float(v) for v in xyz)
    found = dimensions.build(project)
    assert [d.axis for d in found.dimensions] == ["x", "y"]  # 1 % counts; 0.5 % doesn't
    by = {d.axis: d for d in found.dimensions}
    # the width line stands nearer the model than the length line: stacked, the length outermost
    assert by["x"].a[2] < by["y"].a[2] < 0.0
    assert by["x"].a[1] == 0.0 and by["y"].a[0] == 0.0
    assert by["x"].at[0] == pytest.approx(50.0) and by["x"].value == 100.0
    assert dimensions.build(Project()).dimensions == ()


def test_the_scale_bars_length_follows_the_unit():
    from flexus.app import dimensions

    assert dimensions.bar_length(40.0) == (2.0, 80.0)
    units.use("SI · N, mm")
    assert dimensions.bar_length(40.0) == (2000.0, 80.0)
    assert dimensions.bar_text(2000.0) == "2,000 mm"
    assert dimensions.bar_text(2e6) == "2,000,000 mm" and "e" not in dimensions.bar_text(5e-7)
    assert dimensions.bar_text(0.5) == "0.5 mm" and dimensions.bar_text(5.0) == "5 mm"
    project = Project()
    project.nodes = {1: (0.0, 0.0, 0.0), 2: (19999.0, 0.0, 0.0)}
    assert dimensions.build(project).dimensions[0].text == "19,999,000.00 mm"


def test_a_new_forms_numbers_are_restated_in_the_new_units_and_other_text_is_kept():
    from flexus.app import editing

    form = editing.NewForm("node", {"id": "4", "x": "10", "y": "abc", "z": "2"})
    was, now = units.Units.from_json("SI · kN, m"), units.Units.from_json("US · kip, ft")
    got = editing.reunit(form, was, now).texts
    assert float(got["x"]) == pytest.approx(10 / 0.3048) and float(got["z"]) == pytest.approx(
        2 / 0.3048)
    assert got["y"] == "abc" and got["id"] == "4"


def test_the_engines_own_messages_say_lengths_in_the_unit_shown():
    from flexus.fea.mesh import build_mesh

    project = templates.EXAMPLES["Portal frame (2D)"]()
    mesh = build_mesh(project)
    member = next(iter(mesh.chains))
    node = next(n for n in mesh.chains[member] if isinstance(n, tuple))
    assert " m from node" in mesh.describe(node)
    units.use("US · kip, ft")
    text = mesh.describe(node)
    assert " ft from node" in text and " m from" not in text
    project.nodes[2] = (project.nodes[2][0], units.to_si("length", 2.0), project.nodes[2][2])
    with pytest.raises(ProjectError, match=r"node 2 has Y = 2 ft\."):
        build_mesh(project)


def test_a_custom_set_is_based_on_the_system_it_differs_from_in_the_fewest_quantities():
    for name, system in units.SYSTEMS.items():
        assert system.closest_system == name
    custom = units.SYSTEMS["US · kip, in"].with_unit("stress", "psi")
    assert custom.system is None and custom.closest_system == "US · kip, in"
    assert units.SYSTEMS["SI · kN, m"].with_unit("length", "mm").closest_system == "SI · kN, m"
