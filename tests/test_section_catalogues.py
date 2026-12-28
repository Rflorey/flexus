"""The catalogues of standard sizes against the published tables (tests/data/sections): every
rolled size's area and mass, and the published properties of sample sizes of each family; the
designation-dimensioned families (CHS, RHS, SHS, HSS, Pipe) against their standards' formulas;
and find and lookup.

Published values are strings with the tables' own digits: a value matches if it is within the
tolerance of a number that rounds to the published one, as "0.18" stands for 0.175 to 0.185.
Tolerances: A, second moments, Wel, Wpl, the centroid and mass 1 %; It and Iw 3 %, 5 % for the
sloped-flange UPN (the tables' Iw follows the flanges' taper, which thin-walled theory along
sloping middle lines gives to 1 %, and their It El Darwish and Johnston's formula to 2 %).
"""

import json
import math
import time
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from flexus.core.sections import catalogues, outline, properties
from flexus.core.sections.compute import _properties

DATA = Path(__file__).parent / "data" / "sections"
EN = json.loads((DATA / "en.json").read_text(encoding="utf-8"))
AISC = json.loads((DATA / "aisc.json").read_text(encoding="utf-8"))
INCH = 0.0254
#: The tables' units, in SI, by standard and property
UNITS = {
    "EN": {"A": 1e-4, "Iy": 1e-8, "Iz": 1e-8, "Iu": 1e-8, "Iv": 1e-8, "It": 1e-8,
           "Wel_y": 1e-6, "Wel_z": 1e-6, "Wpl_y": 1e-6, "Wpl_z": 1e-6, "Iw": 1e-9,
           "Avz": 1e-4, "c": 1e-2},
    "AISC": {"A": INCH ** 2, "Iy": INCH ** 4, "Iz": INCH ** 4, "It": INCH ** 4,
             "Wel_y": INCH ** 3, "Wel_z": INCH ** 3, "Wpl_y": INCH ** 3, "Wpl_z": INCH ** 3,
             "Iw": INCH ** 6},
}
TOLERANCE = {"It": 0.03, "Iw": 0.03}
SLOPED = {"UPN"}
#: lb/ft of steel at 490 lb/ft³ per in² of area: AISC's 3.4, exactly 490 / 144
LB_FT_PER_IN2 = 490 / 144


def definition(designation):
    e = catalogues.entry(designation)
    assert e is not None, designation
    return SimpleNamespace(shape=e.shape, params=dict(e.params),
                           size=e.designation if e.standard == "AISC" else None), e


def matches(value, published, tolerance):
    """Whether ``value`` is within ``tolerance`` of a number that rounds to ``published``."""
    number = float(published)
    digits = len(published.split(".")[1]) if "." in published else 0
    half = 0.5 * 10.0 ** -digits
    nearest = min(max(value, number - half), number + half)
    return abs(value - nearest) <= tolerance * abs(number)


def deviation(value, published):
    return value / float(published) - 1


def worked_out(standard, designation, key):
    s, e = definition(designation)
    p = properties(s, rho=7850.0)
    if key == "c":
        return p.yc / UNITS[standard]["c"]
    if key == "mass":
        return p.mass if standard == "EN" else p.A / INCH ** 2 * LB_FT_PER_IN2
    return getattr(p, key) / UNITS[standard][key]


SIZES = [("EN", n) for n in EN["sizes"]] + [("AISC", n) for n in AISC["sizes"]]
SAMPLES = ([("EN", n, k) for n, v in EN["samples"].items() for k in v]
           + [("AISC", n, k) for n, v in AISC["samples"].items() for k in v])


@pytest.mark.parametrize("standard, designation", SIZES, ids=[n for _, n in SIZES])
def test_every_rolled_sizes_area_and_mass_are_its_tables(standard, designation):
    """The check that each size's dimensions were typed in right."""
    table = (EN if standard == "EN" else AISC)["sizes"][designation]
    for key in ("A", "mass"):
        value = worked_out(standard, designation, key)
        assert matches(value, table[key], 0.01), (key, value, table[key])


@pytest.mark.parametrize("standard, designation, key", SAMPLES,
                         ids=[f"{n}-{k}" for _, n, k in SAMPLES])
def test_the_sample_sizes_properties_are_the_tables(standard, designation, key):
    table = (EN if standard == "EN" else AISC)["samples"][designation]
    _, e = definition(designation)
    tolerance = TOLERANCE.get(key, 0.01)
    if e.family in SLOPED and key in TOLERANCE:
        tolerance = 0.05
    value = worked_out(standard, designation, key)
    assert matches(value, table[key], tolerance), (value, table[key],
                                                   f"{deviation(value, table[key]):+.2%}")


def test_every_rolled_family_has_its_areas_listed():
    listed = set(EN["sizes"]) | set(AISC["sizes"])
    for e in catalogues.entries():
        if e.family not in ("CHS", "RHS", "SHS", "HSS", "Pipe"):
            assert e.designation in listed, e.designation


@pytest.mark.parametrize("designation, tan_alpha", [
    ("L 100x50x8", "0.258"), ("L 200x100x10", "0.263"), ("L 100x65x7", "0.415"),
    ("L 120x80x10", "0.436"), ("L 75x50x6", "0.436")])
def test_an_unequal_angles_principal_axes_are_en_10056s(designation, tan_alpha):
    s, _ = definition(designation)
    assert matches(math.tan(math.radians(properties(s).alpha)), tan_alpha, 0.01)


def test_every_equal_angle_sits_at_45_degrees():
    for e in catalogues.entries():
        if e.family == "L" and e.sizes["h"] == e.sizes["b"]:
            s, _ = definition(e.designation)
            assert properties(s).alpha == pytest.approx(45.0, abs=1e-9)


def _numbers(designation):
    """The numbers a designation writes, as fractions or decimals."""
    body = designation.split(" ", 1)[-1].lstrip("HSWIPEUNACM")
    return [float(Fraction(part)) for part in body.split("x")]


def test_the_designation_dimensioned_sizes_have_their_standards_areas():
    """CHS, RHS and SHS: EN 10210-2's area with ro = 1.5 t and ri = t; HSS and Pipe: AISC's
    with the design wall 0.93 t and, for HSS, corners 2 t and t. The sizes come from their
    designations, so this also checks that each was read right."""
    for e in catalogues.entries():
        if e.family not in ("CHS", "RHS", "SHS", "HSS", "Pipe"):
            continue
        s, _ = definition(e.designation)
        area = properties(s).A
        if e.family == "Pipe":
            continue  # its designation names a nominal size: test_pipe_sizes
        numbers = _numbers(e.designation)
        unit = 1e-3 if e.standard == "EN" else INCH
        if len(numbers) == 2:  # round
            d, t = numbers[0] * unit, numbers[1] * unit * (0.93 if e.family == "HSS" else 1)
            assert area == pytest.approx(math.pi * (d - t) * t, rel=1e-9)
            continue
        h, b, t = (v * unit for v in numbers)
        if e.family == "HSS":
            t *= 0.93
            ro, ri = 2 * t, t
        else:
            ro, ri = 1.5 * t, t
        expected = 2 * t * (b + h - 2 * t) - (4 - math.pi) * (ro * ro - ri * ri)
        assert area == pytest.approx(expected, rel=1e-9), e.designation


def test_pipe_sizes():
    """ASME B36.10's outside diameters and walls, the design wall 0.93 t: Pipe 4 Std is
    4.500 in by 0.237 in, Pipe 6 XS 6.625 by 0.432 and Pipe 8 XXS 8.625 by 0.875."""
    for designation, d, t in (("Pipe 4 Std", 4.5, 0.237), ("Pipe 6 XS", 6.625, 0.432),
                              ("Pipe 8 XXS", 8.625, 0.875), ("Pipe 1-1/2 Std", 1.9, 0.145)):
        s, _ = definition(designation)
        assert s.shape == "pipe"
        assert s.params == pytest.approx({"d": d * INCH, "t": 0.93 * t * INCH})
    assert catalogues.entry("Pipe 3-1/2 XXS") is None  # B36.10 has none


def test_the_catalogues_cover_the_families():
    families = {(e.standard, e.family) for e in catalogues.entries()}
    assert families == {("EN", f) for f in ("IPE", "HEA", "HEB", "HEM", "UPN", "UPE", "L",
                                           "CHS", "RHS", "SHS")} | {
        ("AISC", f) for f in ("W", "HSS", "Pipe")}
    names = [e.designation for e in catalogues.entries()]
    assert len(names) == len(set(names))
    for name in ("IPE 300", "HEB 200", "UPN 200", "L 100x100x10", "L 100x50x8", "CHS 168.3x8",
                 "RHS 200x100x8", "SHS 100x100x5", "W14x22", "HSS8x4x1/4", "HSS6.625x0.280",
                 "Pipe 4 Std"):
        assert name in names


def test_every_sizes_outline_has_its_area_and_every_size_checks():
    from flexus.core.sections import check_params

    for e in catalogues.entries():
        s, _ = definition(e.designation)
        if e.shape not in ("pipe",):
            assert check_params(e.shape, dict(e.params)) == s.params
        area = sum(0.5 * float(np.sum(r[:, 0] * np.roll(r[:, 1], -1)
                                      - np.roll(r[:, 0], -1) * r[:, 1])) for r in outline(s))
        assert area == pytest.approx(properties(s).A, rel=1e-4), e.designation


def test_every_catalogue_sizes_properties_take_under_a_second():
    sizes = [definition(e.designation)[0] for e in catalogues.entries()]
    _properties.cache_clear()
    start = time.perf_counter()
    for s in sizes:
        properties(s)
    elapsed = time.perf_counter() - start
    assert elapsed < 1.0, f"{len(sizes)} sizes took {elapsed:.2f} s"


# ---- find and lookup ---------------------------------------------------------------------------

def test_find_reads_designations_as_people_type_them():
    def found(text, standard=None):
        return [e.designation for e in catalogues.find(text, standard)]

    assert found("IPE 3") == ["IPE 300", "IPE 330", "IPE 360"]
    assert found("ipe300") == found("IPE  300") == ["IPE 300"]
    assert found("w14")[:2] == ["W14x342", "W14x311"] and all(
        n.startswith("W14x") for n in found("w14"))
    assert found("L100") == [n for n in found("L 100")] and "L 100x100x10" in found("L100")
    assert all(n.startswith("L 100x") for n in found("L100"))
    assert found("HSS 8x4")[0] == "HSS8x4x5/8" and "HSS8x4x1/4" in found("hss8x4")
    assert found("he 200 b") == ["HEB 200"] and found("HE200A") == ["HEA 200"]
    assert found("CHS 168.3×8") == ["CHS 168.3x8"]
    assert found("IPE", "AISC") == [] and found("W14x22", "en") == []
    assert len(found("")) == len(catalogues.entries())
    with pytest.raises(ValueError, match="EN or AISC"):
        catalogues.find("IPE", "BS")


def test_lookup_gives_the_section_with_its_designation():
    s = catalogues.lookup("ipe 300")
    assert (s.shape, s.size) == ("i", "IPE 300")
    assert s.params == pytest.approx({"h": 0.3, "b": 0.15, "tw": 0.0071, "tf": 0.0107,
                                      "r": 0.015})
    w = catalogues.lookup("W14X22")
    assert w.size == "W14x22" and w.params["r"] == pytest.approx((0.735 - 0.335) * INCH)
    hss = catalogues.lookup("HSS8x4x1/4")
    assert hss.params == pytest.approx({"h": 8 * INCH, "b": 4 * INCH, "t": 0.2325 * INCH,
                                        "ro": 0.465 * INCH, "ri": 0.2325 * INCH})
    with pytest.raises(ValueError, match="There is no catalogue size called 'IPE 301'"):
        catalogues.lookup("IPE 301")


def test_an_aisc_size_takes_aiscs_torsion_formula_and_a_typed_in_one_ens():
    w = catalogues.lookup("W24x55")
    typed = SimpleNamespace(shape="i", params=dict(w.params), size=None)
    assert properties(w).It / INCH ** 4 == pytest.approx(1.18, rel=0.005)  # AISC's table
    assert properties(typed).It / INCH ** 4 == pytest.approx(1.225, rel=0.005)
    assert properties(w).Iy == properties(typed).Iy
