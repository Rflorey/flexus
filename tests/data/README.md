# Golden test data

Phase 0 restructures the package without changing what it computes. These files
pin down what it computes today. `tests/test_golden.py` checks every change
against them, and `tests/golden.py` explains what is stored and how it is
compared.

## projects/v1

Project files saved by frame3d 0.2.0 (commit bbf6aa1) with `Project.save`, in
version 1 of the project file format. Users' files look like these, so every
later version must open them and reproduce the results in `golden/`. Never edit
or regenerate them: `test_golden.py` pins each one by its SHA-256, so a
search-and-replace that reaches them fails the tests. When the file format
changes, change `as_saved_today` in `test_golden.py` instead.

- `cantilever`, `simply_supported`, `portal_frame`, `column` and `space_frame`
  are the five examples in the desktop app's File > New from example menu.
- `releases_and_moments` covers end releases of every kind, node moments, member
  loads in local axes, circle and pipe sections, a typed-in section without cy
  and cz (so no stresses), a second material, section roll, and a loose node
  with a support. The app leaves both of those out with a note, and skips
  buckling because of the releases.
- `shear_roll_inclined` covers shear deformation on every section shape that has
  shear areas, rolled sections, inclined columns, a vertical post, two nearly
  vertical posts either side of the app's test for vertical members, a second
  material, local and global member loads, and buckling.

## golden

The results the code must reproduce, one file per case: each project above as
solved by the desktop app, and four models built in `tests/golden.py` with the
`frame3d.Model` API (the two README examples as they stood in 0.2.0, and two
that reach what the app can't). The tests also solve every case with the sparse
solvers forced, against the same files.

Rewrite these files with `pytest --update-golden` only in a change meant to
alter results, never in a Phase 0 restructure. Review the diff, and say in the
CHANGELOG what changed and why. Results that still match keep their stored
digits, so the diff shows only what changed.
