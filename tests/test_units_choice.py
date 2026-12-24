"""U8b: the units a project is shown in: every factor exact, the four systems, the samples the
Units mockup prints, a project's units in its file (version 3), and the portal frame's results
reading the same in every system."""

import json

import numpy as np
import pytest

from flexus.app import reports, templates
from flexus.core import units
from flexus.core.model.project import ProjectError
from flexus.io import native_json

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
    assert data["version"] == 3 and data["units"] == "US · kip, ft"
    assert native_json.from_dict(json.loads(json.dumps(data))).units.name == "US · kip, ft"
    project.units = project.units.with_unit("stress", "psi")
    again = native_json.from_dict(json.loads(json.dumps(native_json.to_dict(project))))
    assert again.units == project.units and again.units.system is None


@pytest.mark.parametrize("version", [1, 2])
def test_earlier_files_open_in_si_kn_m(version):
    data = native_json.to_dict(templates.blank())
    data["version"] = version
    data["units"] = "SI: m, N, Pa, kg; member roll in degrees"  # what they said then
    assert native_json.from_dict(data).units == units.DEFAULT


def test_a_newer_file_is_refused_and_a_bad_units_entry_says_so():
    data = native_json.to_dict(templates.blank())
    data["version"] = 4
    with pytest.raises(ProjectError, match="newer version"):
        native_json.from_dict(data)
    data["version"], data["units"] = 3, "cubits"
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
