# Changelog

## Unreleased

- Checks of steel members to AISC 360-22 (S4), by LRFD or by ASD, beside those to EN 1993-1-1.
  `flexus design` and the agent's tool `check_members` make them for a project with that design
  code, or with `--code aisc-lrfd` and `--code aisc-asd`. They are of tension, compression, bending,
  shear and bending with an axial force (chapters D to H), of buckling about both axes, by twisting,
  and lateral-torsional, for I and H sections, and round and rectangular tubes. Parts that are
  noncompact or slender count for what they carry. The forces are those of the direct analysis
  method: of the frame as it leans and as its members bow, with 0.8 of its stiffness and with the
  notional loads of chapter C. So columns have a K of 1, and the results say how far the frame
  leans, or that it can't stand. They warn of level beams that nothing in the model holds sideways,
  which the forces have as they are drawn. They name the beams that might not pass with loads on a
  top flange that nothing holds, as AISC's formulas suppose loads at mid-depth. The walls of
  European tubes count for 0.93 of their thickness, in the strengths and in the analysis for the
  checks.
  `docs/design-checks-aisc.md` says how the checks are worked out and what they leave out.
  `docs/verification.md` sets them beside 28 strengths and ratios of AISC's design examples, each by
  LRFD and by ASD, which they are within 1 % of. A qualified engineer has to look at the results.
- The checks to either code name the members that weren't checked, such as angles, and are squeezed
  by more than the code lets any strut so slender carry, as the checks of the others count on those.
- `flexus run`, `flexus check` and `flexus design` give their values in the units that the project is
  shown in, on the screen and in the CSV file. They were in kN and m whatever those were.
- Checks of steel members to EN 1993-1-1 (S3). `flexus design FILE` checks every member that is
  ready, in every combination of the loads for strength. It prints the highest utilisation of each
  section, the members that fail, how near the frame, or a part of it, is to swaying over, a warning
  if nothing in the model holds level beams sideways, and what the checks leave out. `--member` adds
  the numbers behind a member's checks, `--csv` writes the checks of every member to a file, and
  `--code` checks a project that has another design code. The checks are of tension, compression,
  bending, shear and all of them together, by the class of the section; of buckling about both axes,
  and by twisting; of lateral-torsional buckling, with the critical moment for the moments along the
  length and the height of the loads; and of compression with bending, by Annex A or B. They cover I
  and H sections, and round and rectangular tubes. A web that buckles in shear goes by EN 1993-1-5.
  A member with a free end is checked as a cantilever, whatever length is typed for it. A section of
  class 4 is checked as if its steel were weaker, and where it buckles, by the effective widths of
  EN 1993-1-5. The agent has a new tool, `check_members`, which works on the project open in the
  window too, as a job with a progress window. The window has no place for the checks of its own
  yet. `docs/design-checks.md` says how they are worked out and what they leave out, and
  `docs/verification.md` sets them beside worked examples from books. A qualified engineer has to
  look at the results.
- Design data (S2), for the checks of members to EN 1993-1-1 and AISC 360-22. A
  project has a design code, or none: EN 1993-1-1:2005 with its partial factors and methods, or
  AISC 360-22 for LRFD or ASD. A material can have a steel grade, whose strengths go by how thick
  the steel is, or strengths of its own; the Materials table has the columns Grade, fy and fu. A
  section says how it is made, which its buckling curve goes by. Flexus works out how long each
  member is when it buckles about each axis from what holds it: supports, and members that join it
  from the side. Pieces in line with nothing between them count as one member. Those that nothing
  holds are listed under Problems once a design code is chosen, and their lengths can be typed, or
  taken from a buckling study. Values that Flexus works out show grey in the tables; type over one
  to change it, and clear it to go back. The agent has two new tools, `set_design_code` and
  `take_study_lengths`, and a table `member_design`. None of this changes an analysis. Project files
  are version 6, and an earlier file opens as it was. The new example Office frame is designed to
  AISC 360-22 in US units, and the S355 of the footbridge and the tower has its grade.
  `docs/design-data.md` says how it all works, where the values are from and what it leaves to you.
  A qualified engineer must check it, the buckling lengths above all.
- The Design tab (S2), as the DesignCode, MemberDesign, MemberDesignAisc and DesignPanels boards
  draw it: Design code, which opens the project's design code in Properties, with its factors, its
  methods and what is ready to check; Buckling lengths, which draws them on the model; Table, the
  Member design table; and Steel grades, which opens the Materials table. The shape that a
  selected member takes as it buckles is drawn about each of its axes, from one point that holds it
  to the next, with its length on it. The members with a length to look at are in the warning
  colour, and counted on a card over the model and in the status bar; the bar under the view steps
  through them. Properties of a member has its lengths, what holds it, its slenderness and, where
  there is one, a link that takes the length of the buckling study; of a material, its strengths by
  how thick the steel is; of a section, how it is made and its buckling curves. A material's Fill in
  from is its Grade now: a list of the steel grades, with what was in it before at the end. The
  Member design table shows only the members to look at if you like, takes the study's lengths for
  those selected, and goes back to those that Flexus finds. The Browser lists Design after the
  model's parts. The example Footbridge 36 m has EN 1993-1-1 for its design code, so the 22 members
  of its top chords are to look at. `docs/design-data.md` has the way through it in five steps, and
  `app_screenshots.py --screen design` draws the boards' screens.
- The Browser gives a section the icon of its shape, the section calculator's: a square tube, an
  angle and a channel had an I section's.
- Fixed: at a screen scaling of 125 % or 150 %, some sizes of the window left a black line, a pixel
  wide, at the edge of the 3D view.
- Fixed: the natural frequencies of a large model that is much too big, as where millimetres are
  typed for metres or one node is miles away, went on for hours, and couldn't be cancelled. They
  come in seconds now, and Cancel stops them. For a building of 20,000 members they take less than
  half the time that they did, and a mode shape points the same way each time that it is solved.
- Fixed: with a New load form open, an undo that left only one load case stopped the rest of the
  window from updating. What is typed in a New form stays now as an undo or redo changes what the
  form asks for.
- Buckling of models whose members have pinned ends (S2). It used to refuse them, and most
  building frames have some. An end that is released in one direction only, or slides, is allowed
  for too, in one study, in the envelope of the combinations and in the plane of a planar frame,
  and the buckling shapes show the ends turning. The golden file `releases_and_moments` has the
  buckling results that it lacked; nothing else in it, and no other golden file, has changed.
- Load cases, combinations and envelopes (S1). A project's loads are in load cases, each with a
  type (dead, live, roof live, snow, rain, wind, earthquake, temperature or other), and the
  members' own weight goes in the one you choose. Combinations add them up with a factor each,
  for strength or for service: type them, or generate those of EN 1990 (6.10, or 6.10a and 6.10b,
  6.12b, 6.14b, 6.15b and 6.16b, with the recommended ψ factors or yours) or of ASCE 7-22 or 7-16
  for AISC LRFD or ASD. A study applies all the loads, one load case, one combination, or an
  envelope: the largest and the smallest of every result over the combinations, and the
  combination that each comes from; and for buckling, the lowest load factor. The Browser lists
  the load cases with their loads, and the combinations. Properties edits them, gives the total
  force of each before anything is solved, says which combinations a load case is in and where a
  combination's factors come from, and adds a study of one. Where there are several load cases,
  the tables of loads have a Case column, and Properties of a load its load case: another one
  there moves the load. Problems warns if the own weight is counted twice, if a combination has
  no loads, and if the load cases changed after the combinations were generated; the results say
  that too. The agent has a new tool, `generate_combinations`, and its others work on load cases,
  combinations and the loads of a study. Editing the combinations makes only the studies that run
  them out of date. A file from before opens with its loads in one load
  case, and a project of one load case looks, works and is solved as before. The factors are the
  codes' recommended ones, and a qualified engineer must check them: `docs/load-cases.md` says
  what the combinations are and what they don't cover.
- The Loads tab (S1), as the LoadCases and Combinations boards draw it: New case and New
  combination, which open New forms in Properties, Point load, Member load, Self-weight, Generate,
  and Table, which opens the Combinations table with a Generate… of its own. Model ▸ Tables has
  Load cases and Combinations too. A right click in the Browser on Loads, a load case, a load,
  Combinations or a combination has what can be done with it: add a load to a load case, move a
  load to another one, generate the combinations, open their table, add a study of one, delete it.
  A study that goes by the name of its loads is renamed when it is given others, and a new static
  or buckling study runs the strength envelope where there are combinations for strength and no
  study of its kind runs it yet. A study's settings in Properties no longer list Self-weight,
  which belongs to a load case. The example Footbridge 36 m has its own weight, a crowd and a wind
  in three load cases, 15 combinations of them to EN 1990, and a static and a buckling study of
  the strength envelope; the Examples menu says in a tip what each example is.
  `docs/load-cases.md` has the way from loads to an envelope in five steps, and
  `app_screenshots.py --screen loads` draws the boards' screens.
- The loads and the envelopes in the 3D view (S1), as the LoadCases, Combinations and Envelope
  boards draw them. Over the model, a card says which loads it is drawn with, those of one load
  case, of every one or of a combination, times its factors, and where new loads go. The stepper
  and the Browser choose them too, Play shows one after another, and the tables of loads hold
  those of the load case shown. Choosing them is no edit. Over the results of an envelope, the
  study card and the stepper choose the envelope or one of its combinations. The envelope's
  diagram and plot have the largest and the smallest curve, with the combination at each peak, and
  Properties lists both, each combination a link to its own results. The shapes say which
  combination they are of, and the tables, CSV files and pictures are of what is shown. A view
  that nobody has turned keeps the model clear of the cards over it, and holds still from one
  combination to the next; fitting a very large model takes a tenth of the time it did.
- + Add study beside STUDIES in the Browser, and Member forces lit there while the 3D view draws a
  force's diagram, as the boards have them.
- Fixed: a force diagram first drawn after a node was moved stayed where the node had been moved
  to once the move was undone; a picture saved of a result after a change of the units had its
  colour bar in the old ones; the 3D view's tools hid the feet of a tall model, and a force
  diagram's key the end of a long one; the key's words for a force that is zero everywhere ran
  out of it; Tab after renaming a row of a table went on from another row; a stepper's button
  that is off was darker than the design's; and the colour legend left its painter open, which
  could end the app.
- Members as solids (X3): Lines | Solid among the 3D view's tools, and Ctrl+L, draw each member
  as the solid its section makes, at true size, turned by its roll, capped so a tube's walls
  show, in the look's member colour with its edges, as the Solid board draws it; the choice is
  kept. A click on a solid selects its member; the selection is drawn in the accent, outlined,
  and over a result only outlined, so its colours stay readable.
  The deflected shape, modes and buckling shapes play on the solids, each section turned with
  the line's tangent, and Results ▸ Stress is then the normal stress at each point of their
  surface (N/A + My·v/Iy − Mz·u/Iz, in the section's principal axes), on the deflected shape, in
  a blue-grey-red scale symmetric about 0, its legend saying Tension and Compression, as the
  SolidStress board draws it. With nothing selected, Properties lists a static study's Max
  tension, Max compression and Max displacement. A general section is drawn as a square of its
  area, and a model of more than a million triangles stays as lines; the status bar says so.
  Twist and the shear centre's offset aren't drawn. The viewport's tools are held to the Solid
  board now, and `app_screenshots.py --screen solid` draws the two boards' screens. See
  `docs/sections.md`.
- The section calculator (X2): a Section dialog, from the Sections table's add button, New
  section… and Edit section… on the Browser's right-click menus (or a double-click on a
  section) and Properties. Pick a catalogue size (EN or AISC, by family, or type to jump to it)
  or a shape and type its dimensions, or a custom outline's corners, which Read DXF… takes from
  a drawing's closed polylines. It draws the section to scale with its dimensions, centroid,
  shear centre and principal axes, lists its properties in the project's units as you type,
  and adds the section or updates it, in one step that Undo takes back. Properties shows a
  selected member's or section's drawing, A, Iy and Iz (Iu and Iv at an angle) with Edit
  section…; its Definition no longer repeats them (an angle's keeps Iy, Iz and the axis u). See `docs/sections.md`.
- Section shapes and their properties (X1): I and H (doubly and singly symmetric, root and toe
  radii, sloped flanges), channel, tee, equal and unequal angle, box (RHS, SHS) and a custom
  outline of corners with holes, beside the rectangle, circle, pipe and general section. Each
  section's area, centroid, second moments, principal axes, elastic and plastic moduli, torsion
  and warping constants, shear centre, shear areas and mass are worked out from its dimensions:
  exactly from its outline of lines and arcs, by the steel tables' formulas for torsion and
  warping, and on a triangle mesh for a custom outline. Catalogues of standard sizes, dimensions
  only, checked against the published tables: EN 10365 IPE, HEA, HEB, HEM, UPN and UPE,
  EN 10056-1 angles, EN 10210-2 CHS, RHS and SHS, and AISC W shapes, HSS and Pipe (832 sizes);
  AISC S, C, MC and L are left out. A section from a catalogue keeps its designation until a
  dimension changes. Angles and other sections whose principal axes are at an angle are
  analysed about those axes: the member is turned by the principal angle as well as its roll,
  and Properties names its forces Vu, Vv, Mu and Mv. The rectangle, circle, pipe and general
  section, and every result of a project of them, are unchanged. Project files are version 4.
  Units gain section moduli, warping constants and mass per length. The agent's new
  `find_sections` tool searches the catalogues, and `add_rows` adds a section by its size alone.
  The examples' IPE 300, HEB 200 and CHS are catalogue sizes now, and the transmission tower's
  members EN 10056-1 angles with their fillets: its top moves 0.03268 m (0.03296 before), its
  first frequency is 3.941 Hz (3.944) and its buckling factor 5.268 (5.309); the portal
  frame's HEB 200 column's peak stress is 75.68 MPa (75.69). See `docs/sections.md`.
- Checks of the agent (A5): `flexus evals` gives Claude eight tasks a user might type, on your
  own account, and grades what it builds by solving it: counts, supports, sections, loads,
  reactions, deflections, forces and frequencies. It says the most a run can cost and asks
  first, and deletes each conversation when its task ends. Each run is kept as a recording of
  its tool calls, with no conversation text, ID or personal detail, which `flexus evals replay`
  and CI play again without the API. `flexus evals grade` checks a project built elsewhere.
  Logs now also mask tool-use, message, user and organisation IDs. See `docs/agent-evals.md`.
- **Sign in with Claude Console** installs what it needs. Where Anthropic's `ant` program is missing,
  the box that says so has **Install and sign in**: Flexus downloads one release of it (12 MB) from
  Anthropic's page on GitHub, checks it against the SHA-256 that they published, keeps it in your
  own Flexus folder, and goes on to the browser. The panel shows how much is here, and Cancel stops
  it. Nothing else on the computer changes. This is for Windows; elsewhere the box opens the
  releases page, as before. See `docs/agent-assistant.md`.
- The Assistant (A4): Claude in the desktop app's own window, on Anthropic's Managed Agents, in
  a new Assistant tab beside Properties. It lists what Claude reads, changes (each with Undo)
  and runs, links the nodes and members it names, and asks in a card before a study runs or
  anything is deleted. Sign in with a Claude Console account or save an API key in Windows
  Credential Manager. Each conversation shows its cost against a budget, and can be deleted;
  Settings has a new Assistant page. No key,
  ID or conversation text is written to a project, a log or a crash report, and every log masks
  what looks like one. The new `assistant` extra (anthropic, keyring) is part of `gui`. The
  agent link and the Assistant run their tools one at a time through one server in the window.
  See `docs/agent-assistant.md`.
- An agent can read a folder and set up a model from it (A3). `list_folder` and `read_file`
  read Flexus projects, CSV and Excel tables, DXF drawings, and PDFs and images, which it can
  look at as pictures (re-encoded, without their metadata). `import_tables` imports rows from a
  CSV or Excel file, matching headers and converting units, and `import_dxf` makes members from
  a drawing's lines. Each shows what it will add first, and is one Undo step, all or nothing.
  The new `files` extra (openpyxl, ezdxf, pypdfium2, Pillow) does the reading, and `gui` and
  `mcp` include it.
- An agent can work on the project open in the desktop app (A2b): `flexus mcp --window`, with
  Settings ▸ AI agents ▸ Let agents work on the open project turned on (off on a new install).
  Flexus asks before letting one in, shows each change as it happens as one Undo step named for
  the agent, runs studies through its own Jobs, and says in the status bar who is connected,
  with Disconnect. One agent at a time, from this user's account only; only the names you
  choose to always allow are stored. The setup is in `docs/agent-mcp.md`.
- `flexus mcp [FILE] [--workdir DIR]` (A2a) serves the agent tools over MCP's stdio transport,
  so Claude Desktop or Claude Code, signed in with your own Claude account, can build, run and
  report on a project file, without a window. Flexus holds no key and makes no network call.
  Each tool has a title and says whether it only reads or can lose work, calls run one at a
  time, and the log names each call's tool and outcome, not its arguments or result. It needs
  the new `mcp` extra (`uv sync --extra mcp`). The setup is in `docs/agent-mcp.md`.
- CI scans the whole history for API keys, tokens and private keys on every push and pull request
  (gitleaks 8.30.1, downloaded and checked against its published SHA-256, with what it finds kept
  out of the log). `.gitignore` keeps `.env` files, key and certificate files, and credential and
  secret JSON files out of commits.
- Flexus has a set of tools for an AI agent (A1), in `flexus.app.agent`: describe the open
  project and read its tables and problems; add, change and delete rows; generate beams, portal
  and building frames, trusses and lattice towers; set units, settings and studies; run studies
  and read their results; undo and redo; start, open, save and export. Each change is one Undo
  step through the session, refused for the same reasons a person's would be. An Assistant
  panel comes later. The reference is `docs/agent-tools.md`.

## 0.4.0

The new desktop app now opens by default: `python main.py`, `flexus-gui` and `flexus gui` start
it. The classic app opens with `--tk` or `FLEXUS_GUI=tk` for this release, and goes in the next.
`pip install -e ".[gui]"` and `uv sync --extra gui` now install the new app, and `qt` is another
name for `gui` until then.

- The new app is the default (U12). `flexus.gui.DEFAULT_APP` and `main.py`'s are `qt`; `--tk`,
  or `FLEXUS_GUI=tk`, asks for the classic app. When the new app can't start and `--qt` didn't
  ask for it, what it says ends with a note that `--tk` opens the classic app (or, with
  `FLEXUS_GUI=qt`, that the variable asked for the new one); it still opens no window, and not
  the classic app in its place. `main.py` looks for a Python that can run the new app, as it did
  for `--qt`, so `py -3 main.py` finds this folder's `.venv`. The `gui` extra is now the new
  app's packages (PySide6, VTK, PyVista, matplotlib and the rest) and `qt` another name for it;
  the install advice says `uv sync --extra gui`. CI syncs `--extra gui` alone, and its core-only
  job checks `flexus gui --tk` (needs matplotlib), `--qt` and the default (the new app's
  install line). The README describes the new app as the desktop app, with the classic one in a
  paragraph. Every behaviour the classic window tests prove is now proved for the new app too:
  most had a test already, and tests/gui_qt/test_classic_parity.py ports the five that hadn't
  (the material presets, the elements per member typed in the study's settings and run, every
  example drawn in every view and result, the cantilever's diagram in display units, and what
  stops the app from starting said in a box when there is no console).
- The new desktop app has a command search, as the Search mockup draws it. Ctrl+K, or a click on
  the title bar's "Search commands and model" button, turns it into a field in place (the accent
  and its ring, an Esc chip for the Ctrl K one) with a popup under it, 460 px wide: up to 5
  commands, then up to 4 parts of the model and "N more in the Browser", which puts the query in
  the Browser's filter. It searches every command of the ribbon's pages and the command bar, by
  name and tip, a menu's items too (a table, a new study), and the parts as the Browser lists
  them (nodes, members, sections, materials, supports, loads, studies, and their groups, a group
  that matches with its rows following it). Whole words rank first, then the starts of words, then
  the inside of them; the matched letters are heavier. Up and Down move, Enter runs the command or
  selects the part as a Browser click does (the 3D view marks it, Properties shows it, its row is
  revealed), Esc or a click elsewhere closes it. A command that is off is listed greyed, with its
  tip, or "Wait for the analysis to finish.", where it says where it lives, and never runs. What it
  finds is `flexus.app.search`, tested without Qt; on a model of 20,000 members a keystroke takes
  under 100 ms.
- Results ▸ Export has Animation between Image and CSV: it saves the mode shape the 3D view shows
  (a modal or buckling mode, drawn deformed) as an animated GIF. Save animation, as the Animation
  mockup draws it, asks the size (the 3D view's, 1280 × 720 or 1920 × 1080), the length in cycles
  (1 to 10, 1 to start; a cycle is the 48 frames of the mode's sequence), 12, 24 or 30 frames a
  second (a GIF counts in hundredths of a second, so 24 shows each frame 40 ms, 12 80 ms and 30
  30 ms), whether it loops forever or plays once, and whether the colour legend and the study
  card are drawn in the pictures; it says what the file will weigh, worked out from the pixels and
  frames before it is made (`flexus.app.animation.estimate_bytes`, measured on the footbridge's
  mode). The frames are drawn off screen, so the window's view, camera and playing are as they
  were; Esc or Cancel in the progress window stops it and leaves no file. One palette of 256
  colours serves every frame, so colours don't flicker, with up to 192 of the colour bar's colours
  exact. Pillow writes the file: `pillow>=13.0` joins the `qt` extra. Animation is off, with a tip
  that says why, until a mode shape is shown. An animation may have 500 million pixels in all its
  frames (about 0.5 GB in memory, as the writer keeps each frame until the file is whole): past
  that the dialog says "Too large to save: about N GB of frames in memory. Choose fewer cycles or
  a smaller size." in the error colour and Save… is off.
- In the new desktop app a right click in a table of the bottom panel, one of the model's or one
  of results, opens a menu, as the Table export mockup draws it: Copy (Ctrl+C), Copy whole table,
  and Export table to CSV…, which writes the rows the table shows, its filter applied, with their
  headings and units, as Results ▸ CSV writes them (UTF-8 for Excel, numbers to 6 significant
  figures, a tick box as yes or no) to "<project> <table>.csv". The bottom panel's export button
  is Export table to CSV while a table is shown, and Export plot as before elsewhere. A right
  click outside the selection selects the row under the pointer first.
  While a table of results is out of date, as Results ▸ CSV is, Export table to CSV is off, in
  the menu and on the panel's button, with the tip "The results are out of date: run the study
  again to export them."; the model's tables always export, and Copy stays.
- The new desktop app has Undo and Redo, as the Undo mockup draws them: two buttons in the tab row,
  left of Run, with Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z (a text field that has text to undo, or a table's cell editor that has the keyboard,
  undoes its own text first; otherwise the keys are the window's). Every edit is a step, made by Properties, a New form, a
  table (a cell, a paste, Add, Delete), Delete with its cascade, the units, the self-weight, or a
  study's add, rename, duplicate, delete or settings; undoing brings back the project, its
  revision (so the title's `*` goes when you undo back to the saved file) and the results solved
  for it. The tips say what they would do ("Undo Change member 7 (Ctrl+Z)", the key muted, in the
  mockups' tip box, as every tip in the app now is) and the status bar
  what was done ("Undid Change member 7."). While an analysis runs they say so, as editing does.
  A session keeps up to 100 edits to undo, fewer for a large model (50 for 20,000 members, about
  250 MB), and the results that only the history holds (those of states you could undo or redo to)
  are kept to 250 MB too: past that, the oldest are let go, and undoing to such a state shows its
  studies as not run. `flexus.app.session.ProjectSession` has `undo`, `redo`, `undo_label`, `redo_label`,
  `stale_of`, `steps_back_to` and `steps_back_to_results`, and its "edited" Event the new fields `step`, `steps` and
  `restored_studies`; the Tk app is as it was (its `mark_changed` clears the history).
- In the new desktop app, results that an edit made out of date no longer vanish: the 3D view
  keeps drawing them, greyed (a force diagram in its greyed colours, the members' lines and supports under it, a contour or shape in its
  colour map with a quarter of the chroma, the legend, key and peak labels likewise), the study
  card says "Out of date" with Run (F5) and Undo (which takes back all the edits since the run in
  one go, "Undo 3 edits"), the Browser says "Out of date · press Run (F5)" with its dot in the
  warning colour and the other studies' loop mark, Properties and the plot say "From the last run,
  before your edit" and mute their values, and result tables that are open stay open, their rows
  muted. Running the study again replaces them; undoing back to the state they were solved for
  shows them in colour again. The status bar adds "The results are out of date." to an edit's
  message (the Tk app keeps its own words).
- Flexus is no longer under the MIT License: all rights are reserved (`LICENSE`), with
  `license = "LicenseRef-Proprietary"` in `pyproject.toml`, the license line gone from
  `CITATION.cff`, and Help ▸ About saying so. The fonts keep the SIL Open Font License.
- A new example, Transmission tower 34 m: a 132 kV double-circuit lattice suspension tower, a
  tapered body (7.0 m to 2.4 m at 18 m) under a straight cage with three cross-arms each side
  and an earth-wire peak at 34 m, 112 nodes and 336 members in five angle sections (computed
  from their legs, set at their real orientation through each member's roll), on four pins,
  under its own weight and the everyday wind on its wires. It solves in about half a minute,
  so the test that runs every example's analysis in the window takes the earlier six, and the
  tower has tests of its own.
- The new desktop app shows the model's seven input tables (Nodes, Members, Sections, Materials,
  Supports, Point loads, Member loads) in the bottom panel, as the Tables mockup draws them. The
  Model tab's Tables menu, and a double-click on a part's group row in the Browser, opens one as a
  closable tab after Jobs, raising a low panel to the mockup's height; each has a strip (the
  count of rows, the table's hint, a filter that matches any cell's text, Add and Delete), a grid
  (numbers and ids right-aligned in the mono font, worked-out columns muted with an fx mark, tick
  boxes, the selected rows tinted with a chevron in each choice cell) and a last line that adds a
  row. Cells edit in place (double-click, F2 or typing; a drop-down for a choice, Space or a click
  for a tick; Enter, Tab and Escape): a refused value keeps its editor open with the cell in a
  danger ring and the reason in a chip under it. Ctrl+V pastes tab-separated cells at the current
  cell as one edit and Ctrl+C copies the selected rows; a paste that is refused changes nothing
  and says which cell in the status bar and the Log. Add opens the New form in Properties, and
  Delete asks first, as the ribbon's do. Selecting rows selects them in the 3D view, Properties,
  the Browser and the status bar, and a selection made elsewhere selects its rows; the status bar
  counts the table's rows, and the Browser draws the table's source row highlighted. The tables
  follow every edit, the units and another project, and are lazy, so a table of 20,000 members
  opens in a fifth of a second. `Column.align` of the id and node columns is now "right". The
  classic Tk app and the `flexus` command are unchanged.
- The new desktop app shows and reads values in units the person chooses, per project
  (`flexus.core.units.Units`, four systems: SI · kN, m, SI · N, mm, US · kip, ft and US · kip, in,
  or a Custom set of one unit for each of twelve quantities). A project holds its units, saved in
  its file (format version 3; versions 1 and 2 open as SI · kN, m; files stay SI underneath), and
  changing them marks it unsaved but leaves its results as they are. Properties, the Browser, the
  3D view's legend, diagram key and peak labels, the Plot, the result tables, the Log, CSV export
  and typed text in the forms all follow. The status bar's units item shows "m · kN · s" or the
  like and opens a menu of the systems and Units settings…; Settings has a Units section (cards,
  twelve lists, "Use for this project") that sets the units for new projects. View gains a Show
  group: Dimensions draws the model's overall length, width and height on it with value chips,
  and Scale bar, on by default, a true-length bar at the foot of the 3D view. The classic Tk app
  and the `flexus` command stay metric and unchanged.
- The new desktop app edits the model. Properties' DEFINITION rows are editors for what the input
  tables can change (`flexus.app.tables`, the single source of what each part's fields are, how
  typed text is read and what is refused, with the Tk app's messages): a choice (section, material,
  releases, support kind, shape, axes) is a drop-down in the mockups' select box with its chevron,
  a number or a name a line edit in the same box with its unit after, a tick a small check box.
  Return, Tab or leaving a field commits it as one edit ("Updated member 7."), a choice or tick at
  once, and Escape puts the value back; text typed back as shown changes nothing. A refused value
  stays as typed, the box outlined in the look's warning colour and the reason under its row.
  A member shows its Start and End nodes and Roll, a section the size fields of its shape, a
  material its name, E, ν and density with "Fill in from" its presets, and a point load or a
  member load, chosen in the Browser's Loads rows, its components and axes. With several nodes or
  several members selected (Ctrl+click in the Browser or the 3D view) each field shows the value
  they share, or Mixed, and committing it sets it on all of them in one edit. The ribbon's new
  Geometry (Node, Member, Delete), Model (Section, Material, Support) and Loads (Point load,
  Member load, Self-weight) tabs add parts through a New form in Properties, filled in from what
  is selected (a member takes its nodes from two selected nodes), with Add (Return in a field
  too) and Cancel (Escape); Delete, in the ribbon, the 3D view and the Browser, asks first and
  deletes a node with its members, support and load as one edit. While an analysis runs nothing
  can be edited. The Browser's Loads rows select the load itself (`("node_load", node)` and
  `("member_load", member)` selections), and `Project.update_members` changes many members with
  one check. The classic Tk app and the `flexus` command are unchanged
- Studies are saved in the project. The new desktop app lists a project's studies (Static, Modal
  or Buckling, each with a name, its elements per member, and its modes or buckling modes) in the
  Browser, and the Studies tab of the ribbon, as the Dynamics mockup draws it, adds them (New
  study, a menu of the three kinds), copies them (Duplicate, which names the copy "<name> (2)" and
  so on), and changes the current one's settings (Settings: its own elements per member and modes,
  grouped apart from the model's Planar frame and Self-weight, which every study solves with).
  A study is renamed in its row (F2, or Rename in the row's menu: the part after the dash is
  edited in place; a name is trimmed, 1 to 60 characters and unique among the studies of its
  kind, in any case, and a refused one is said in the status bar) and deleted (the Delete key or
  Delete in the menu, after asking; a project keeps at least one study). Run (F5) solves the
  current study only, and Run all (Shift+F5 when nothing runs; while one runs the key is Stop's)
  every study one after another, each its own job in Jobs and entry in the Log, named by its
  title; Stop stops the one that runs and drops those waiting. Each study keeps its own results:
  choosing a study shows them in the 3D view, the stepper, Properties, Plot, the Browser and the
  tables; running one leaves the others' alone; an edit of the model makes every study's results
  out of date, one of a study's own settings only that study's. The project file is version 2: a
  `"studies"` list of `{"id", "name", "kind", "elements_per_member"}`, with `"modes"` for a modal
  study and `"buckling_modes"` for a buckling one; the settings are saved as before, and are
  what a new study starts from. Version 1 and frame3d files, and a new project, get the three
  studies Static "All loads", Modal "<n> modes" and Buckling "All loads" made from their
  settings. `flexus.core.model.project.StudyDef` and `Project.studies`, `analysis.solve(project,
  study)` and the session's per-study results (`ProjectSession.results_of`) are for any front
  end. The classic Tk app and the command line are unchanged: they solve all three analyses
  together with the model's settings, and ignore the studies
- The new desktop app's bottom panel is the mockups': the tabs Plot, Problems (with the count of
  them), Log and Jobs, and at their right Export plot and Maximise, in every look at 100 %, 125 %
  and 150 %. The Summary tab is gone: an analysis's summary is an entry of the Log, which keeps
  the time of each project made new, opened or saved and each run (started, finished with the
  time it took and its summary, refused, failed or stopped), as text that can be selected and
  copied; the results tables (Displacements, Reactions, Member forces, Natural frequencies,
  Buckling) open as closable tabs after Jobs when the Browser's Results rows ask for them, and
  Results > CSV still exports them. Plot draws the force along the selected member, the one the
  3D view shows (My where it shows none), in two stacked panels sharing x with its companion
  (My and Vz, Mz and Vy; N and T have one), filled on the tension side with the same signs as
  the diagrams, with a playhead that the pointer, a click and the arrow keys move, and for a
  modal or buckling study each mode's frequency or load factor, the playhead on the mode the
  stepper shows and a click choosing one; Export plot saves a PNG, an SVG or the numbers as CSV.
  Problems lists the model's checks and a run's notes and refusals, each with a link that
  selects the member or node it names, and the status bar shows the first one. Jobs lists each
  background run with its state, progress, time and Stop. What the mockups don't draw is
  designed here: the Problems, Log and Jobs tabs' rows, the close crosses of the tables' tabs,
  the strip's reading at the playhead, the plot's look in a card wider than the mockup's, and
  the checks for a member too short (under 1 % of the model's extent), a part not connected to a
  support, a planar model off its plane and a load on a node no member uses. The Plot, Problems
  and Jobs tabs' data come from `flexus.app.plots`, `flexus.app.problems` and
  `flexus.app.eventlog`, for any front end
- A new example, Footbridge 36 m: the steel footbridge the design mockups draw, two Warren
  trusses in twelve 3 m panels joined by cross beams and plan bracing, 50 nodes and 131
  members, carrying its own weight and a 5 kN/m² crowd. Its member 7 is the mockups' B7, with
  the forces they quote. It solves in about three seconds. Tests that solve and draw every
  example in every way now take the five earlier ones (`templates.FIRST_EXAMPLES`): some hold
  them to what only a small model does (a background run bit for bit equal to a direct one,
  which the bridge's twin trusses' nearly equal buckling modes aren't; labels shown; the span
  as the reference size). The bridge has tests of its own, its member 7's forces among them.
- The new desktop app's Properties panel is the mockups', read-only, drawn to them in every
  look at 100 %. Selecting a member shows its Definition (section, material, length and
  releases, in the mockups' boxes without their chevrons, and its nodes and line load), its
  Results for the current study (each force's value at the member's two ends and at its peak,
  with where, which the Diagrams mockup draws, the peak stress), and the Study settings; a node
  its position, support, load and the members at it, and its movements, rotations and
  reactions; a section its size and properties, a material its constants, with the members that
  use them; Self-weight what it is; and several things at once, their counts, total length and
  largest forces. Results follow the current study and, for Modal and Buckling, the mode the 3D
  view's Mode box shows ("Results at mode 3"). A study (with nothing selected, the current one)
  shows its state, when it ran, how long it took, why it was skipped or didn't run, the
  analysis's notes and its results in brief. Every section folds under its heading, by mouse
  or by Tab and Space, and stays folded for that kind of thing for the session; a folded
  Study settings says its settings in a line, as the mockup draws it. The panel scrolls under
  its header when it is taller than the window. Any text can be selected, Ctrl+C copies it or,
  with none selected, the rows as tab-separated text, and a screen reader hears each row as
  "N: −412.6 kN". What the mockups don't draw is designed here: the folding of the sections
  that have no chevron, the Results rows of the member's ends and peaks, and what a study,
  a section, a material and several things at once list. The studies' run time, last run and
  state now come from `flexus.app.studies`, and `flexus.app.inspector` lists what Properties
  shows for any front end
- The new desktop app's Browser is the mockups' tree, drawn to them in every look, at 100 %,
  125 % and 150 %: under MODEL, with Filter the browser and Collapse all, the model's parts,
  Geometry with its Nodes and Members, Materials, Sections, Supports, Connections and Loads,
  each with every node, member, material, section, support, release and load under it, made
  only as they show, so the 20,000 members of a large model list in under half a second;
  then STUDIES and RESULTS. Self-weight is now listed and counted with the loads, so the
  portal frame has "3 loads". A click anywhere on a group opens or closes it. A node,
  member, section, material or Self-weight picked in the Browser or the 3D view is the
  window's selection: the 3D view marks it (a section or material its members), Properties
  heads it, the status bar counts it, and the Browser draws every row of it selected,
  without opening a group to show it. Today's analysis is shown as three studies, Static,
  Modal and Buckling, one of them current: each says whether it has run, is running, with
  the analysis's latest message, finished ("6/6 modes"), was skipped and why, didn't run,
  failed or is out of date after an edit, and RESULTS lists the current one's results, which
  show in the 3D view or the bottom panel, the modes each at its frequency or load factor;
  the 3D view's Show and Mode boxes and the Browser agree. Filter (Ctrl+F) keeps the rows
  whose names hold what is typed, with the groups above them. The keyboard walks the list as
  Explorer's tree, the selection following it onto a row of the model, with a ring in the
  accent while it is in use; screen readers hear a tree named Browser, each row's state too.
  What the mockups don't draw is designed here: Filter's field, a row under the pointer, and
  the marks of a study running, skipped, refused, failed or out of date.
  `docs/design/tools/browser_rows.py` reads a mockup's Browser as rows, and
  `app_screenshots.py` draws the Browser beside the mockup's (`--browser-rows`, `--expand`,
  `--study`, `--states`)
- The new desktop app has Settings (Home ▸ Settings, a gear, or Ctrl+,), built to the
  Settings mockup in every look, at 100 % and at Windows' 125 % and 150 %. Its one page so
  far, Appearance, has a card for each look, a small window of it with a picture of its 3D
  view; Match Windows, with the looks it shows in light and in dark mode; and the 3D view's
  colour scale for results, the look's own or Viridis, Cividis, Plasma, Turbo or Rainbow
  (the classic blue to red), and its background, the look's own, white for reports or
  black, which saved pictures take too. Each change shows at once, everywhere; OK keeps
  it, Cancel, Escape or closing puts back all it changed, and Reset to defaults gives a new
  install's choice. Picking a look turns Match Windows off, as View ▸ Theme does. The
  keyboard reaches every control, the arrow keys go round the cards, and a ring shows
  where the keyboard is while it is in use. Results are now drawn in the look's colour
  scale, as the mockups draw them, rather than the classic blue ramp, and a dialog's title
  bar in Midnight is its title colour over the dialog's own. `design_tokens.py` now also
  writes each look's miniature and the Settings lists, `docs/design/tools/theme_previews.py`
  makes the looks' pictures (about 180 KB), and `app_screenshots.py --screen settings`
  draws the dialog beside its mockup
- The new desktop app's window is built to the mockups in `docs/design`, in the look
  chosen: Windows' own title bar in the look's colours, on every window it opens, the
  command bar's tabs, Home, Studies, Results and View, with Run and Stop, the ribbon of
  each tab's commands, which folds away, and the panels on cards: the Browser, with how
  many of each part the model has, the 3D view, the results in the bottom panel, which
  Maximise makes fill the middle, and Properties, with what the 3D view picked, what the
  results say of it and the study's settings, which fold away. Their gutters resize
  them, and View hides and shows them, with Reset layout to put them back; the window
  keeps its layout from one start to the next. The status bar says the units, what is
  selected and how long the analysis took. View ▸ Theme picks one of the four looks, or
  Match Windows, which a new install starts with, follows Windows' light and dark mode.
  Tab reaches every command, Alt+H, Alt+S, Alt+R and Alt+V pick the tabs, Shift+F5 stops
  an analysis that F5 started, Ctrl+E exports the results to CSV and Alt+Enter opens the
  study's settings. The menus and the buttons under the 3D view are gone: Home has New,
  Examples, Open, Save, Save as and Help, Results has Save image and Export to CSV, as
  Image and CSV, and View has the four views, under Camera. The analysis settings, on
  the old toolbar, are now the study's settings, in a dialog (Studies ▸ Settings, or
  Edit in Properties). The icons come from the mockups too, through
  `docs/design/tools/design_tokens.py`, which now also writes `flexus.gui.themes.icons`,
  and `flexus.gui.themes.css` reads the looks' CSS. The tabs that edit a model,
  Geometry, Model and Loads, and the search box come when they work.
  `docs/design/tools/app_screenshots.py` draws the window beside the mockups, on the
  Results tab, which they show, and on Home, in every look, for a pull request to show
- The new desktop app's four looks, Daylight, Drafting, Graphite and Midnight, in
  `flexus.gui.themes`: every colour, font, size and 3D setting comes from the mockups the
  app is built to, which are now in `docs/design` with pictures of every screen in every
  look. It also measures contrast, so tests check that text and marks stand out enough
  on every surface of every look. Flexus now ships the fonts the looks use, Inter, IBM
  Plex Sans and Mono, JetBrains Mono and Space Grotesk, under the SIL Open Font License:
  about 3.7 MB
- The Tk desktop app's help texts, member diagrams and colours moved to
  `flexus.app.help`, `flexus.gui.diagrams` and `flexus.gui.palette`, where a new
  desktop app can share them. The import rules now count Qt and VTK as UI toolkits,
  and allow no Qt binding but PySide6
- The start of a new desktop app, built with Qt (PySide6) and drawing in 3D with VTK
  through PyVista, to replace the Tk one once it does all that one does. So far it is for
  developers: `uv sync --extra gui --extra qt`, then `uv run python -m flexus.gui.qt`. The
  new `qt` extra installs it, and CI runs its tests on Windows and Ubuntu, with software
  OpenGL for the 3D view
- `flexus.fea.shapes` gives a member's deflected shape between its nodes from the beam
  element's own shape functions: cubic Hermite, or for shear beams the interpolation that
  matches their Timoshenko stiffness, plus the deflection of the member's own uniform load,
  with released ends turning apart from their nodes. A planar frame is drawn held in its
  plane (`planar=True`), as planar frame mode holds a member split into elements. Drawn
  from one element per member, the shape lands on the nodes of the same model split into
  40 elements per member, to within 1e-9 of the largest movement, where straight lines
  between the same nodes miss by up to 92%. The one exception is a shear beam in a planar
  frame whose section's axes are at an angle to the plane, because its analysis itself
  changes a little with the split. `BeamTable.from_model` gathers what it needs from a
  model once, and `sample_table` then samples every beam together. The desktop app still
  draws straight lines through the analysis nodes
- `flexus.app.viz` turns a project and its results into scenes for a 3D view, as plain
  arrays any front end can draw: the members, nodes, supports and loads; the deflected
  shape, in about 8 straight pieces per member sampled by `flexus.fea.shapes`, so that a
  member split into fewer elements still bends between its nodes; stresses, with no
  colour where a section has no cy and cz; and mode and buckling shapes, normalised, as
  cycles a view can play. It fits the 3D, Front, Top and Side views with a parallel
  projection and Z up, finds the node or member under the pointer, and describes it in
  one line. Its automatic exaggeration draws the largest movement at 12% of the span of
  the members analysed, as the desktop app does, but of no more than 2.5 typical member
  lengths, so that a 150 m frame of 20,000 members isn't folded up; on every example the
  two are the same. The desktop app doesn't use any of it yet
- The new desktop app opens and saves projects as the Tk app does, with File ▸ New, New
  from example, Open, Save and Save as. New, New from example and Open ask first about
  unsaved changes, as closing the window does. It also opens a project file named on its
  command line (`uv run python -m flexus.gui.qt frame.json`). Help ▸ Quick start, Units and
  axes and About show the Tk app's help. The window keeps its size, place and layout, and
  the folder last used, from one start to the next. It can't draw, solve or edit a project
  yet: its Model panel counts what the project holds, and its 3D view, Results and Member
  diagrams tabs say what is to come. `ProjectSession.subscribe` tells a front end of each
  change to the session, as an `Event`: a project loaded, edited or saved, or results kept
- The new desktop app solves projects. Run analysis (F5) runs in the background, as in the
  Tk app: an analysis that takes more than a moment gets a progress window with Cancel,
  and while it runs, Run analysis becomes Stop analysis, and New, New from example, Open,
  Save as and the settings wait for it to end. Closing the window then asks first whether
  to stop it. The progress window keeps the person out of the main window until Cancel is
  pressed, and then lets go of it while the analysis stops: the window can be used and
  closed again, and Save as works again, so that a project never saved can be saved on
  the way out. Results count only for the project as it was when the analysis started. The
  Results tab shows the summary and a table for each kind of result, as the Tk app's does,
  Ctrl+C copies the cells selected in a table for a spreadsheet, and Export to CSV writes
  the same file as the Tk app. The toolbar holds the analysis settings: Planar frame,
  Include self-weight, Elements per member and Modes. `ProjectSession.edit` makes an edit
  all or nothing, on a copy of the project, which replaces the project once the edit is
  complete, so a project replaced never changes. `flexus.app.analysis.solve` is the job
  that solves a project and works out its report
- The new desktop app opens with `--qt`, as in `flexus gui --qt`, `flexus-gui --qt` and
  `python main.py --qt`, or with the `FLEXUS_GUI` environment variable set to `qt`, for a
  double-click on `main.py` say. The Tk app still opens without either, and with `--tk` or
  `FLEXUS_GUI=tk`; both flags, or anything else in `FLEXUS_GUI`, are refused with exit
  status 2. Asked for but unable to start, the new app says why, in the terminal or in a
  message box, naming `FLEXUS_GUI` when that asked for it, and opens no window: the Tk app
  doesn't open in its place. `main.py` looks for a Python that can run the app asked for,
  so `py -3 main.py --qt` switches to the repository's `.venv` once that has the `qt`
  extra. Only the Tk app makes its Windows DPI call, which, made before Qt starts, would
  leave the new app blurred on a monitor with another scale. `flexus gui` still says what
  the Tk app needs without opening a window, but its message no longer starts with
  "flexus: ". In the terminal, Ctrl+C and Ctrl+Break close the new app's window, asking
  about unsaved changes as its close button does, and end it with exit status 130, as they
  end the flexus command
- The new desktop app shows a project in 3D, drawn by VTK from `flexus.app.viz`:
  `python -m flexus.gui.qt frame.json`. Dragging turns the model about Z, which stays up,
  the wheel zooms and a shift-drag pans; buttons and the keys 1 to 4 look from the 3D,
  Front, Top and Side views, F fits the model to the window again, seen from the same
  direction, and a click marks a node or member. A planar frame opens from the front.
  Supports are drawn as solid glyphs of their kind, and the model is labelled while it has
  at most 150 nodes and members. The window shows first, saying the 3D view is loading,
  which takes a few seconds; where Qt has no OpenGL 3.2 the view is a picture that VTK
  draws off screen instead, or a message saying why there is none. Points go to VTK
  measured from the middle of the model, so a frame far from the origin, in a surveyor's
  coordinates, is drawn and picked as exactly as one near it. `--smoke-test` now draws a
  project in the interactive view, clicks a member and presses keys that VTK would take,
  and the interactive view's own tests run, in hidden windows, with
  `QT_QPA_PLATFORM=windows pytest -m native tests/gui_qt` (`xcb` on Linux)
- The new desktop app shows a project's results in 3D, as the Tk app does. After a run, its
  3D view turns from the model to the deflected shape, coloured by how far each point moves,
  over the members' original position in grey. Show, over the view, turns to the stress in
  the members, grey where a section has no cy and cz, or to a mode or buckling shape, which
  Mode picks by its frequency or load factor: the whole shape, scaled so that its largest
  movement is 1 m before it is exaggerated. Exaggeration is Auto, or a number typed in, and
  anything else goes back to Auto, as does a number over a million times Auto's. A colour
  bar on the right says what the colours mean, and a title what the result is. A click
  marks a node or member where the result draws it, and as in the Tk app, a result draws
  the supports of the nodes analysed only. Save image, under the view, saves a PNG picture
  of it, drawn again with smoother lines, adding .png to a name that doesn't end in it, and
  the 3D, Front, Top and Side buttons are under the view too, as in the Tk app. Ticking
  Planar frame turns the view to the front, and unticking it back to 3D, as in the Tk app.
  Two things differ from the Tk app: shapes are drawn from the element's own shape
  functions (`flexus.fea.shapes`), so a member split into few elements still bends between
  its nodes; and Auto draws the largest movement at 12% of the size of the members
  analysed, which is the span, as in the Tk app, but no more than 2.5 typical member
  lengths, so that a large model isn't folded up. On the five examples the two rules give
  the same exaggeration. `flexus.app.views` holds the rules of the view: which views a
  project's results have, what the Mode box says, what an exaggeration typed in counts as,
  each result's title, and the round values its colour bar is marked at.
  `flexus.app.analysis.solve` also lays out the lines the results are drawn on, off the
  window's thread; if that fails, it keeps the results, and the view lays the lines out
  itself, saying in its place what went wrong. `viz.fit_view` can keep room at the top of
  a view for a title (`reserve_top`). `--smoke-test` now also solves the project and
  checks that the interactive view draws its deflected shape, and draws on after Save image
  has drawn a picture of it beside the view; `--no-solve` checks the model only

## 0.3.0

- The code is split into layers that import only downward. `flexus.core` holds what
  every engine shares: dof names, member axes, the linear solvers, display units, and the
  project model that the desktop app edits (`flexus.core.model.project`). `flexus.fea` is
  the beam engine: the `Model` facade, the element matrices (`flexus.fea.elements.beam`),
  materials, sections, assembly, results, and the static, modal and buckling analyses,
  plus the mesher that splits a project's members into elements (`flexus.fea.mesh`) and
  the checks it runs first (`flexus.fea.checks`). `flexus.io.native_json` reads and
  writes project files, which are unchanged. `flexus.app` is for what any user interface
  needs apart from drawing. So far `flexus.app.session` keeps the project being edited
  (its file, whether it has unsaved changes, and its latest results), `flexus.app.reports`
  solves a project and reports its results (tables, summary and CSV export), and
  `flexus.app.templates` holds the worked examples and material presets, and
  `flexus.app.jobs` runs analyses in the background. Every result is unchanged, bit for
  bit, and the lint job checks the layers. As
  in 0.2, with SciPy 1.15 or newer the sparse eigen solvers that large models use vary at
  round-off from run to run
- `flexus.model`, `flexus.elements` and `flexus.properties` (`frame3d.model` and the others
  in 0.2) are kept as old module paths, and go in a later release. A name taken from one
  still works but warns with `FlexusDeprecationWarning`, naming the import to use instead,
  such as `from flexus import Model`. `from flexus import Material, Model, Section` and
  the result classes are unchanged. Other changes for old code:
  - `from flexus.elements import *` and the like give only the moved names, not the `np`,
    `math` and `dataclass` those modules had imported
  - The old paths no longer hold the code, so setting or patching a name on them changes
    nothing. The switch to sparse eigen solvers, for one, is now
    `flexus.core.linalg.DENSE_LIMIT`
  - `Model`'s private helpers, such as `_local_element` and `_load_vector`, are gone, so a
    subclass that overrides one changes nothing; their code is now in `flexus.fea.assembly`.
    Overriding `assemble()` or `solve_static()` still changes the analyses that call them,
    as in 0.2
  - Results pickled by 0.2 still load, with warnings; load and save them again before the
    old paths go
- Large projects load much faster, and their static and buckling results take less time,
  with every result unchanged bit for bit. Loading a project compared each node and each
  member with every one before it, so a file with 20,000 members took over a minute to
  read; now it takes a fraction of a second. (The desktop app still takes minutes to draw
  a model that big.) `Project.add_nodes` and `Project.add_members`
  add many in the same way, with the checks and messages of `add_node` and `add_member`,
  adding none if one is refused, and `Project.members_by_node` lists the members at every
  node at once. Member results no longer rebuild a map of every node's place each time one
  is asked for, which made the static and buckling results of a model with thousands of
  members take minutes, and the check for pinned joints no longer goes through every
  member at each node
- A malformed project file, such as one with a number too big for a float or nested too
  deep to read, is refused with a message, as other damaged files are, rather than with a
  Python error. A project file that starts with a UTF-8 byte-order mark, as PowerShell
  writes them, opens
- Saving a project and exporting results to CSV write a temporary file beside the target,
  which then replaces it, so a failure, or two saves at once, can't leave a damaged file
- When Save As fails in the desktop app, the project keeps its old file and name. It used
  to be renamed after the file that couldn't be written, and to point at it
- Python 3.12 or newer, with NumPy 2.0 and SciPy 1.13 or newer. CI tests on Windows and
  Ubuntu with Python 3.12 to 3.15, plus a run with only NumPy and SciPy at their oldest
  supported versions, and its lint job checks import rules with import-linter. `uv.lock`
  pins the development environment: `uv sync`, then `uv run pytest`
- Renamed to Flexus. The package is `flexus`, the desktop app starts with `flexus-gui`,
  and the repository moves to github.com/Rflorey/flexus. Scripts that `import frame3d`
  keep working with a `flexus.FlexusDeprecationWarning`; the old name goes in a later
  release. Projects are saved as Flexus projects, and files saved by frame3d still open.
  If you installed frame3d-fea, run `pip uninstall frame3d-fea` before installing
  Flexus: removing it afterwards also removes the `frame3d` compatibility package
- The desktop app runs analyses in the background, so the window stays responsive while
  they run. An analysis that takes more than a moment shows a progress window saying what
  it is doing, whose Cancel stops it at the next point where it can; solving the equations
  of a large model can't be stopped part-way. Models just under the size where the solvers
  switch to sparse matrices (1,500 unknowns) are solved with dense ones, which can hold up
  the window for a second or two. `flexus.app.jobs` runs such jobs for any front end, and
  `flexus.core.jobs` is how an analysis reports its progress and how the engines learn
  that they should stop
- The `flexus` command, and `python -m flexus`. `flexus run FILE` solves a project and
  prints the summary of its results, with `--csv OUT` to write every result table too and
  `--analysis` to choose static, modal or buckling, and `--strict` to stop when one
  asked for doesn't apply. `flexus check FILE` runs the checks a project must pass before
  it is solved, without solving it, and `flexus gui` opens the desktop app. The exit status
  is 0 when it worked, 2 for a problem with the command line, a file or the model, 1 when
  the desktop app couldn't start or something went wrong inside Flexus, and 130 when
  stopped with Ctrl+C
- Desktop app (`flexus-gui`, or `python -m flexus.gui`) for building and solving frames
  without writing Python: input tables, static, modal, and buckling results, 3D views of
  deflected and mode shapes, member force diagrams, result tables, CSV export, JSON project
  files, and worked examples. Install it with the `gui` extra.
- `main.py` starts the desktop app from the repository folder without installing the
  package. If the Python running it can't run the app, it switches to the folder's `.venv`
  or the newest Python 3, and otherwise says what to install
- CI installs the `gui` extra and runs the window tests on a virtual display
- Golden-file tests: the five example projects and two more, saved in the version 1 file
  format, must keep opening and reproduce their stored results, as must the README models
  and two more models built with the library. `pytest --update-golden` rewrites the
  results after a change meant to alter them. Other new tests check that importing the
  solver loads neither tkinter nor matplotlib, and that `examples/verification_report.py`
  still runs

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
