# Flexus

A small 3D beam finite element solver in Python. It builds frame models from nodes and
beam elements, solves them for static loads, reports member forces and stresses, finds
natural frequencies, and computes linear buckling loads. Every result type is checked
against a closed-form solution in the test suite.

I wrote it to keep the fundamentals of structural FEA in one readable place: element
matrices, coordinate transformation, sparse assembly, boundary conditions, static
condensation, and the eigenvalue solvers, with nothing hidden behind a framework. It is
built from textbook theory only.

Flexus was called frame3d-fea up to version 0.2. Scripts that `import frame3d` still
work, with a deprecation warning; change them to `import flexus`. If you installed
frame3d-fea, run `pip uninstall frame3d-fea` before installing Flexus: both install the
`frame3d` compatibility package, so removing frame3d-fea afterwards removes it too
(`pip install --force-reinstall --no-deps flexus` puts it back).

## Install

```bash
git clone https://github.com/Rflorey/flexus.git
cd flexus
uv sync
uv run pytest
```

[uv](https://docs.astral.sh/uv/) installs the exact versions in `uv.lock`. With pip
instead, run `pip install -e ".[test]"` and then `pytest`.

`uv sync` also installs PySide6, which the desktop app's tests use. PySide6 has no
build for Linux with a glibc older than 2.34 or for macOS before 14, so there `uv sync`
fails; run `uv sync --no-dev --group test --group lint` instead, and then
`uv run --no-sync pytest`.

Needs Python 3.12 or newer, NumPy 2.0 or newer, and SciPy 1.13 or newer. Developed on
Python 3.13. CI runs the tests on Windows and Ubuntu with Python 3.12 to 3.15, and once with
only NumPy and SciPy at their oldest supported versions.

## Example

A 3 m steel cantilever with a 10 kN tip load, then a modal analysis:

```python
from flexus import Material, Model, Section

steel = Material.isotropic(E=200e9, nu=0.3, rho=7850.0)
section = Section.rectangle(b=0.1, h=0.2)   # b along local y, h along local z

m = Model()
for i in range(9):
    m.add_node(i, (3.0 * i / 8, 0, 0))
for i in range(8):
    m.add_beam(i, i, i + 1, steel, section)

m.fix(0)                    # clamp the root
m.add_load(8, fy=10e3)      # 10 kN at the tip, global Y

res = m.solve_static()
print(res.u(8, "uy"))       # 0.027 m, which is P L^3 / 3 E Iz

forces = res.internal_forces(0)          # N, Vy, Vz, T, My, Mz along beam 0
print(abs(forces["Mz"][0]))              # 30000 N m at the root
print(res.stresses(0)["sigma_max"][0])   # extreme-fiber stress at the root, Pa

modal = m.solve_modal(n_modes=3)
print(modal.frequencies)    # Hz
```

Buckling works the same way. Apply a compressive load and ask for load factors:

```python
col = Model()
for i in range(17):
    col.add_node(i, (3.0 * i / 16, 0, 0))
for i in range(16):
    col.add_beam(i, i, i + 1, steel, section)
col.fix(0)                                # clamped base, free top
col.add_load(16, fx=-1e3)                # 1 kN reference compression
print(col.solve_buckling(1).load_factors[0] * 1e3)   # critical load in N
```

## Desktop app

For anyone who would rather not write Python, there is a desktop app. Enter nodes,
members, sections, materials, supports, and loads in tables, press Run analysis, and read
the deflected shape, stresses, mode shapes, member force diagrams, and result tables.
Results export to CSV for Excel, and projects save as JSON files.

It is built with Qt and draws its 3D view with VTK. To install what it needs, in this folder:

```bash
uv sync --extra gui
```

With pip, `pip install -e ".[gui]"`. The `gui` extra brings PySide6, VTK, PyVista and
matplotlib. Then start it in any of these ways:

- `uv run flexus gui`, or `uv run flexus-gui`, in this folder.
- `py -3 main.py` on Windows, or `python3 main.py` elsewhere. `main.py` runs the code in this
  folder without installing the package. If the Python running it is too old or lacks
  the app's packages, it switches to this folder's `.venv` or the newest Python 3 when that
  has them, and otherwise says what to install.
- Double-click `main.py` on Windows.
- `python -m flexus.gui` or `python -m flexus.gui.qt`.

Each of these takes a project file to open, as in `uv run flexus gui frame.json`. When the app
can't start, it says why, in the terminal or in a message box, and opens no window. File >
New from example (Home ▸ Examples in the new app) has a cantilever, a simply supported beam,
a portal frame, an Euler column, a small 3D frame, a two-storey office frame in US sizes and
units (its design code AISC 360-22, its combinations to ASCE 7-22), the 36 m footbridge of the
design mockups (EN 1993-1-1, its loads in load cases, their combinations to EN 1990), and a 34 m
transmission tower to start from.

The app works in m, mm, kN, kN m, and MPa, with Z pointing up. It splits each member into
several elements, checks the model for mechanisms and unsupported parts before solving,
and says what to fix in plain words.

![The classic desktop app showing a portal frame's deflected shape](docs/desktop-app.png)

The classic app, built with Tk, stays for this release (0.4) and goes in the next. Start it
with `--tk`, as in `uv run flexus gui --tk` or `py -3 main.py --tk`. To have it open by
default, set the `FLEXUS_GUI` variable to `tk`: on Windows, run `setx FLEXUS_GUI tk` once
and open a new terminal; elsewhere, `export FLEXUS_GUI=tk`, in your shell's profile for
every terminal. `FLEXUS_GUI` asks for an app wherever neither `--qt` nor `--tk` does, so
`flexus-gui` and double-clicking `main.py` follow it too. To go back to the new app, delete
the variable: on Windows, search the Start menu for "Edit environment variables for your
account". The classic app needs only matplotlib and the Tkinter that comes with most Python
installers.

### Using the desktop app

The window is built to the design in `docs/design`: tabs of commands across the
top, with Run and Stop at the right, the model's parts on the left, the 3D view and the
results in the middle, and Properties on the right, in four looks, Daylight, Drafting,
Graphite and Midnight. View ▸ Theme picks one, or Match Windows follows Windows' light and
dark mode, as a new install does. Home ▸ Settings (Ctrl+,) shows them as cards, picks the
looks Match Windows shows in light and dark mode, and the 3D view's colour scale for
results and its background, white for reports, say: each change shows at once, and Cancel
puts it all back. It opens and saves projects, from files and from
the examples (Home), shows them in 3D, to turn and zoom, solves them in the background
(Run, F5) with a progress window and Stop, shows their results in 3D and in the bottom
panel, exports them to CSV, saves pictures of the view and animations of a mode shape as GIF
files (Results), and shows the help
(Home ▸ Help). Its section calculator picks a catalogue size or draws a shape from its
dimensions with its properties ([docs/sections.md](docs/sections.md)). It edits the model through Properties, the ribbon's New forms and the Model
tab's tables, and the studies' settings (Studies ▸ Settings, or Edit in Properties). The Loads
tab adds load cases, the loads in them and their combinations, typed, or generated for a design
code (Loads ▸ Generate): [docs/load-cases.md](docs/load-cases.md) has the way from loads to an
envelope of results in five steps. The Design tab has what a check of the members to a design code
goes by: the code, the grade of the steel, and how long each member is when it buckles, which
Flexus works out and shows on the model, and you can type over
([docs/design-data.md](docs/design-data.md)). The checks themselves have no place in the
window yet: `flexus design` runs them, or an agent does (see below). Undo and
Redo, in the tab row (Ctrl+Z, Ctrl+Y or Ctrl+Shift+Z), take any edit back or make it again, up
to 100 of them, fewer for a very large model. Results that an edit made out of date stay on
screen, greyed, with the study card's Run (F5) and Undo, until a run replaces them or undoing
brings them back in colour.

Drag to turn the model about Z, keeping Z up, shift-drag to move it and use the wheel to
zoom. View ▸ Camera, or the keys 1 to 4 with the view clicked, look from the 3D, Front,
Top and Side views, and F fits the model to the window again, seen from the same
direction. A click on a node or member marks it, and Properties says what it is (see
below). Tab reaches every command on the
command bar and ribbon, and Alt with the first letter of a tab picks it, as Alt+H does Home.
F5 runs the current study, Shift+F5 runs every study (or stops the one that
runs), Ctrl+E exports the results to CSV, Alt+Enter opens the study's settings and Ctrl+,
opens Settings. Ctrl+K opens the search in the title bar: type a few letters and it lists the
commands (by name and tip, with where each lives and its key) and the model's parts as the
Browser lists them; Up and Down move, Enter runs the command or selects the part as a click in
the Browser does, and Esc closes it. A command that is off is listed greyed, with why.

Results ▸ Animation saves the mode shape the 3D view shows, modal or buckling, as an animated GIF
that plays in a browser, Word or PowerPoint: the size (the 3D view's, 1280 × 720 or 1920 × 1080),
how many cycles, the frame rate (12, 24 or 30 a second), whether it loops, and whether the colour
legend and the study card are drawn in it. It is off until a mode shape is shown. A right click in
any table of the bottom panel, the model's or a result's, copies the selected rows or the whole
table (Ctrl+C copies the selection), and Export table to CSV… writes the rows the table shows,
its filter applied, with their headings and units, as Results ▸ CSV writes them; the export button
at the right of the panel's tabs does the same while a table is shown.

The Browser, on the left, lists the model's parts with every node, member, material,
section, support, release and load under them; a click on one selects it, as a click in
the 3D view does, and the 3D view marks it (a section or material, the members using it),
Properties heads it and the status bar counts it. Under STUDIES, the project's studies, each
Static, Modal or Buckling with a name (a new project has three, Static "All loads", Modal "6
modes" and Buckling "All loads"), each saying whether it has run, is running, finished, was
skipped and why, or is out of date after an edit; a click makes one current, and RESULTS lists
its results, which a click shows in the 3D view or the bottom panel. + Add study beside STUDIES, or
Studies ▸ New study, adds one (a Static, Modal or Buckling study, with the settings' defaults),
Duplicate copies the current one and Settings changes its loads, elements per member and modes; F2
renames the study in its row, Delete deletes it after asking, and a right click on its row has Run,
Rename, Duplicate, Delete and Settings…. Each study keeps its own results, which are saved in the
project's file as studies but not as results. Filter the browser (Ctrl+F) keeps the rows whose names
hold what is typed; Collapse all closes every group. The arrow keys walk the list, Space or Enter
acts on a row, and Escape clears the selection. In a project with several load cases, Loads lists each
of them with its loads, and Combinations the load combinations; a study applies all the loads, one
load case, one combination, or an envelope of the combinations. A right click on Loads or a load
case adds a load, on a load moves it to another load case, on Combinations generates them or opens
their table, and on a load case or a combination adds a study of it. A card over the model then
says which loads it is drawn with, those of one load case, of every one or of a combination, and
chooses others, as the bar under the view does step by step. Design, the last of the model's
parts, says which design code the project has: a click shows it in Properties, and a right click
opens the table of the members' buckling lengths.

Properties, on the right, says what is selected: under its head, a Definition
of the member's section, material, length and releases, the node's position, support and
load, the section's size, the material's constants, or what several things
selected at once come to; for a member or a section, its Section, drawn, with its area and
second moments and Edit section…; for a member, its buckling lengths and what holds it, and for a
material, its strength; then, once the project is solved, the Results of the current study
for it, at the end and peak of each force along a member, a node's movements, rotations and
reactions, and for Modal and Buckling at the mode the 3D view's Mode box shows; and the
Study settings, with Edit. With nothing selected it lists the current study: its state,
when it ran, how long it took, why it was skipped or didn't run, its notes and its results
in brief. Each section folds under its heading, by mouse or keyboard (Tab, then Space), and
stays folded for that kind of thing for the session; the panel scrolls when it is taller
than the window; any text in it can be selected with the mouse, and Ctrl+C copies it, or
with none selected, the whole panel as tab-separated rows for a spreadsheet.

Lines | Solid, among the 3D view's tools (Ctrl+L), draws each member as the solid its section
makes, at true size and turned by its roll, and the results on the solids, the Stress as the
normal stress at each point of their surface, tension red and compression blue
([docs/sections.md](docs/sections.md#members-drawn-as-solids)); a model too large for that stays
as lines, and the status bar says so.

Once the project is solved, the view shows its deflected shape, coloured by how far each
point moves, in the look's colour scale (Settings can choose another), over the members'
original position in grey. Show, over the view, turns to
the stress in the members, or to a mode or buckling shape, which Mode picks by its
frequency or load factor. Exaggeration draws the movements larger than they are: Auto draws
the largest at 12% of the model's size, or type a number and press Return. Results ▸
Image saves a PNG picture of what it shows.

With pip, `pip install -e ".[gui,test]" "pytest-qt>=4.5"` installs it and what its tests
need. `uv sync` installs PySide6 and pytest-qt for those tests in any case, but they skip
unless the `gui` extra is installed too. They run on Qt's offscreen platform, where the 3D
view is a picture that VTK draws off screen. The interactive view's own tests need Qt's
platform for the screen, and run, in hidden windows, with
`QT_QPA_PLATFORM=windows uv run pytest -m native tests/gui_qt` (`xcb` on Linux).
`python -m flexus.gui.qt --smoke-test picture.png` checks, showing nothing, that the
interactive view draws on this machine, picks what is clicked, and draws the project's
results, which it also saves a picture of, as Results ▸ Image does; `--no-solve` checks
the model only. The app logs to
`flexus-gui.log`, in `%LOCALAPPDATA%\Flexus\logs` on Windows and in `~/.local/state/flexus`
elsewhere. It keeps its window's size, place and layout, the folder last used, its look and
whether the members are drawn as lines or solids, in Qt's settings for Flexus: in the registry under `HKEY_CURRENT_USER\Software\Flexus` on Windows,
and in `~/.config/Flexus` on Linux. Without OpenGL 3.2, as over some remote desktops, it
shows the 3D view as a picture, or says why it can't; `FLEXUS_VIEWPORT=interactive`,
`image` or `none` chooses.

The `gui` extra brings PySide6, VTK and PyVista: about 550 MB more on disk (VTK 307 MB,
PySide6-Essentials 221 MB), from downloads of about 170 MB on Windows and 230 MB on Linux.
On Linux, PySide6 needs glibc 2.34 or newer (Ubuntu 22.04, Debian 12, RHEL 9 or later).
Each new version of Python needs a PySide6 release that supports it. uv doesn't compile the
packages' bytecode as it installs them, so the first start after an install takes several
seconds longer; set `UV_COMPILE_BYTECODE=1` before `uv sync` to compile it then, as pip
does.

## Command line

`flexus run` solves a project file and prints the summary of its results that the desktop
app's Results tab shows. `--csv` also writes every result table to a CSV file for Excel,
and `--analysis` picks static, modal or buckling, separated by commas.

```bash
uv run flexus run frame.json --csv "frame results.csv"
uv run flexus check frame.json
uv run flexus design frame.json
uv run flexus gui frame.json
```

`flexus run` applies all the load cases of a project together, whatever combinations it has.
`--strict` makes it stop if a modal or buckling analysis that was asked for doesn't apply
to the model, rather than noting that it was skipped. `flexus check` runs the checks a
project must pass before it is solved, without solving it. `flexus design` checks the steel
members to EN 1993-1-1 or to AISC 360-22 in every combination of the loads for strength, and
prints how much of what they carry is used: [docs/design-checks.md](docs/design-checks.md) has
an example, the options and what the checks leave out. Results are in the units that the project
is shown in. `flexus gui` opens the
desktop app, which needs the `gui` extra (`uv sync --extra gui`), or with `--tk` the classic
one (see above). `python -m flexus` works the same way. The exit status is 0 when it
worked, whether or not every member passes its checks, 2 for a problem with the command line, a
file or the model (the message says what),
1 when the desktop app couldn't start or something went wrong inside Flexus, and 130 when
stopped with Ctrl+C. To try it, save a project from the desktop app, or use one of the
files in `tests/data/projects/v1`.

`flexus mcp` lets Claude Desktop or Claude Code, signed in with your own Claude account, build,
run and report on Flexus models in project files, and `flexus mcp --window` on the project open
in the desktop app. It needs the `mcp` extra;
[docs/agent-mcp.md](docs/agent-mcp.md) says how to set it up. The agent can also read a project
folder (Flexus projects, CSV and Excel tables, DXF drawings, PDFs and images) and import tables
and DXF lines into the model, showing what it will add before it does.

The desktop app's Assistant puts Claude in the Flexus window itself, in the Assistant tab beside
Properties, on a Claude Console account with its own billing: describe a structure or attach
drawings and tables, and it builds, checks and runs the model, each change with Undo, asking
before it runs or deletes anything. [docs/agent-assistant.md](docs/agent-assistant.md) says how
to use it and sign in, what it costs and what Anthropic keeps.

`flexus evals` checks the agent: it gives Claude tasks a user might type, on your account, and
grades the models by solving them. [docs/agent-evals.md](docs/agent-evals.md) has the tasks, what
a run costs and what is kept.

## What is in it

- 12-dof beam with axial, torsion, and biaxial bending, in Euler-Bernoulli form or, with
  `shear=True`, Timoshenko form (needs shear areas on the section)
- Section roll about the member axis, and an optional "up" vector for orientation
- Section helpers for rectangles, circles, and pipes, with torsion constants, extreme
  fiber distances, and shear areas
- Section shapes worked out from their dimensions (`flexus.core.sections`): I and H (singly
  symmetric, root and toe radii, sloped flanges), channel, tee, equal and unequal angle, box
  and a custom outline with holes: area, second moments, principal axes, elastic and plastic
  moduli, torsion and warping constants, shear centre and shear areas, exactly from the
  outline or by the steel tables' formulas, and numerically for a custom outline. Angles and
  other sections at an angle are analysed about their principal axes. See
  [docs/sections.md](docs/sections.md)
- Catalogues of standard sizes, checked against the published tables: EN IPE, HEA, HEB, HEM,
  UPN, UPE, angles, CHS, RHS and SHS, and AISC W, HSS and Pipe, found as they are typed
  ("IPE 3", "W14x22")
- End releases (pins and slots) by static condensation; in buckling, where an axial force turns
  a released end away from equilibrium, as unknowns of their own
- Consistent mass matrix
- Nodal loads and uniform line loads, in local or global axes
- Load cases (dead, live, roof live, snow, rain, wind, earthquake, temperature), and combinations
  of them for strength and for service, typed, or generated for EN 1990 or for ASCE 7-22 or 7-16
  with AISC's LRFD or ASD. A National Annex or the building code in force may change their
  factors, and a qualified engineer must check them; [docs/load-cases.md](docs/load-cases.md)
  says what they are and what they don't cover
- Checks of steel members to EN 1993-1-1 and to AISC 360-22, LRFD or ASD, for I and H sections and
  round and rectangular tubes: the strength of the sections, buckling, lateral-torsional buckling
  and bending with compression, in every combination for strength, with the numbers behind each
  check. To EN 1993-1-1 they say how near the frame is to swaying over. To AISC 360-22 they go by
  the forces in the frame as it leans, by the direct analysis method. A qualified engineer has to
  look at the results; [docs/design-checks.md](docs/design-checks.md) and
  [docs/design-checks-aisc.md](docs/design-checks-aisc.md) say how they are worked out and what
  they leave out
- Design data for those checks: the design code, steel grades with their strengths by thickness, how
  each section is made, and the length that each member buckles over about each axis, worked out
  from what holds it or taken from a buckling study. A qualified engineer must check it;
  [docs/design-data.md](docs/design-data.md) says how Flexus works it out and what it leaves to you
- Envelopes of load combinations: the largest and the smallest of every movement, reaction, force
  and stress, the lowest buckling load factor, and the combination that each comes from
- Sparse assembly and solve, with reactions at supports
- Member end forces, internal force diagrams, and extreme-fiber normal stress
- Natural frequencies and mass-normalised mode shapes
- Linear buckling load factors and mode shapes from the geometric stiffness matrix

## Verification

[docs/verification.md](docs/verification.md) lists each benchmark, the closed-form result,
and the error. Static results match to machine precision. Modal frequencies and buckling
loads converge at fourth order with mesh refinement, from above. The checks of steel members are
set beside worked examples from books.

## Limits

- Supports fix a dof to zero. There are no prescribed displacements, springs, or
  inclined supports.
- Mass matrices carry no shear or rotary inertia terms, even for shear-deformable beams.
- No warping torsion and no nonlinear analysis: the warping constant and shear centre are
  worked out for each section, but a member is analysed on its centroid line.
- Buckling uses first-order member axial forces, so it does not capture P-delta moment
  amplification.
- Stresses are normal stresses at the extreme fibers. Shear and torsional stresses are
  not computed.

## Possible next steps

Elastic supports, prescribed displacements, transient response by modal superposition,
and warping torsion for open sections. Issues and pull requests are welcome.

## Citing

If this is useful in your work, see `CITATION.cff`.

## License

All rights reserved. See `LICENSE`.

The desktop app's fonts (Inter, IBM Plex Sans and Mono, JetBrains Mono and Space Grotesk)
ship unmodified under the SIL Open Font License 1.1. Their licences are in
`src/flexus/gui/themes/fonts/licenses`, and `fonts/SOURCES.json` says which release each
file came from.
