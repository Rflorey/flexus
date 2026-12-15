"""Model is a facade over flexus.fea: its code moved there, and what a Model does didn't change.

That includes what a subclass can change. The analyses call the model's own assemble()
and solve_static(), as they did before the split, so overriding them still works. The
example is springs to ground, which Flexus doesn't have yet.
"""

import typing

import pytest

import flexus
from flexus import Material, Model, Section
from flexus.core.dofs import DOF_NAMES
from flexus.fea import Beam

E, G, L, I, P = 200e9, 80e9, 2.0, 8e-6, 1e3


class Springs(Model):
    """A Model with springs to ground, added to K by overriding assemble()."""

    def assemble(self, with_mass=False):
        self.calls.append("assemble")
        K, M, ids = super().assemble(with_mass)
        K = K.tolil()
        for (node, dof), k in self.springs.items():
            i = 6 * ids.index(node) + DOF_NAMES.index(dof)
            K[i, i] += k
        return K.tocsr(), M, ids

    def solve_static(self):
        self.calls.append("solve_static")
        return super().solve_static()


def cantilever(model):
    """A cantilever along X with a tip load down and along its axis."""
    model.add_node(1, (0.0, 0.0, 0.0))
    model.add_node(2, (L, 0.0, 0.0))
    model.add_beam(1, 1, 2, Material(E=E, G=G, rho=7850.0), Section(A=1e-3, Iy=I, Iz=I, J=2 * I))
    model.fix(1)
    model.add_load(2, fx=-P, fz=-P)
    return model


def test_a_subclass_that_overrides_assemble_changes_every_analysis():
    k = 15 * E * I / L**3  # springs holding the tip sideways and up and down: 5 times stiffer
    plain, sprung = cantilever(Model()), cantilever(Springs())
    sprung.springs, sprung.calls = {(2, "uy"): k, (2, "uz"): k}, []

    uz = sprung.solve_static().u(2, "uz")
    assert uz == pytest.approx(-P / (3 * E * I / L**3 + k), rel=1e-9)
    assert sprung.calls == ["solve_static", "assemble"]

    sprung.calls.clear()
    assert sprung.solve_modal(1).frequencies[0] > 1.5 * plain.solve_modal(1).frequencies[0]
    assert sprung.calls == ["assemble"]

    sprung.calls.clear()
    assert sprung.solve_buckling(1).load_factors[0] > 1.5 * plain.solve_buckling(1).load_factors[0]
    assert sprung.calls == ["solve_static", "assemble", "assemble"]


@pytest.mark.parametrize("cls", [*(getattr(flexus, n) for n in flexus.__all__), Beam],
                         ids=lambda c: c.__name__)
def test_type_hints_still_resolve(cls):
    """typing.get_type_hints worked on these classes before the split; keep it working."""
    assert typing.get_type_hints(cls)


def test_a_static_result_still_hints_its_model():
    assert typing.get_type_hints(flexus.StaticResult)["_model"] is flexus.Model
