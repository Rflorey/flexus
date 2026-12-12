"""Bad input should fail loudly, with a message."""

import pytest

from frame3d import Material, Model, Section

from conftest import MAT, SEC


def test_material_and_section_checks():
    with pytest.raises(ValueError):
        Material(E=-1.0, G=1.0)
    with pytest.raises(ValueError):
        Material(E=1.0, G=1.0, rho=-1.0)
    with pytest.raises(ValueError):
        Material.isotropic(E=200e9, nu=0.5)
    with pytest.raises(ValueError):
        Section(A=0.0, Iy=1.0, Iz=1.0, J=1.0)
    with pytest.raises(ValueError):
        Section(A=1.0, Iy=1.0, Iz=1.0, J=1.0, cy=-0.1)
    assert Material.isotropic(200e9, 0.3).G == pytest.approx(200e9 / 2.6)


def test_model_checks():
    m = Model()
    m.add_node(1, (0, 0, 0))
    m.add_node(2, (1, 0, 0))
    with pytest.raises(ValueError):
        m.add_node(1, (5, 5, 5))
    with pytest.raises(ValueError):
        m.add_node(3, (0, 0))
    with pytest.raises(KeyError):
        m.add_beam("a", 1, 9, MAT, SEC)
    with pytest.raises(ValueError):
        m.add_beam("a", 1, 1, MAT, SEC)
    m.add_beam("a", 1, 2, MAT, SEC)
    with pytest.raises(ValueError):
        m.add_beam("a", 1, 2, MAT, SEC)
    with pytest.raises(ValueError):
        m.fix(1, ("ux", "bogus"))
    with pytest.raises(KeyError):
        m.fix(7)
    with pytest.raises(ValueError):
        m.add_load(1, fq=1.0)
    with pytest.raises(KeyError):
        m.add_load(7, fx=1.0)


def test_coincident_nodes_give_zero_length():
    m = Model()
    m.add_node(1, (0, 0, 0))
    m.add_node(2, (0, 0, 0))
    with pytest.raises(ValueError):
        m.add_beam("a", 1, 2, MAT, SEC)
    assert "a" not in m.beams


def test_empty_model():
    m = Model()
    with pytest.raises(ValueError):
        m.assemble()
