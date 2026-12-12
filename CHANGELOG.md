# Changelog

## 0.2.0

- Member end forces, internal force diagrams along members, and extreme-fiber normal stress
- Beam end releases by static condensation
- Timoshenko (shear-deformable) beam stiffness
- Linear buckling load factors and mode shapes from the geometric stiffness matrix
- `Section.rectangle`, `Section.circle`, `Section.pipe`, and `Material.isotropic`
- Input checks on materials, sections, nodes, beams, supports, and loads
- Public `Model.beam_axes`
- README examples are now tested; ruff configuration added

## 0.1.0

- Initial release: 12-dof Euler-Bernoulli beam, static and modal solvers, closed-form tests
