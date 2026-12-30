# The desktop app's design

The new desktop app is built to look exactly like the mockups here: their layout, sizes,
colours, fonts, icons and wording are its specification.

- **mockups/**: the screens, as pages a browser can show. `Main.dc.html` is the FEA screen,
  then `Dynamics.dc.html`, `Multibody.dc.html`, `Diagrams.dc.html` (the FEA screen with the
  force diagrams: the bending moment My drawn on every member, with its key and its peak
  labels), the `Settings.dc.html` dialog, the `Units.dc.html` page of it, and
  `Dimensions.dc.html` (View ▸ Show, the units menu, dimension lines and the scale bar) and
  `Tables.dc.html` (the Model tab's Tables menu and the Members table in the bottom panel) and
  `Undo.dc.html` (Undo and Redo in the tab row, and the results of the last run drawn greyed, out of
  date, after an edit), `Search.dc.html` (the command search, Ctrl+K), `Animate.dc.html` (the
  Animation button and its Save animation dialog over the window), `Animation.dc.html` (that dialog
  alone), `TableExport.dc.html` (the bottom panel's table menu), and `Section.dc.html`,
  `SectionShape.dc.html` (the Section dialog), `Solid.dc.html` (the members drawn as solids,
  with the viewport tools' Lines | Solid, and Properties' SECTION block) and
  `SolidStress.dc.html` (the normal stress on the solids, with its legend),
  `LoadCases.dc.html` (the Loads tab's ribbon, and the load cases in the Browser, the 3D view and
  Properties), `Combinations.dc.html` (the Combinations table, and a combination in the 3D view,
  the stepper and Properties),
  `Generate.dc.html`, `GenerateAisc.dc.html` (the Generate combinations dialog),
  `StudyLoads.dc.html` (the loads in Study settings),
  `Envelope.dc.html` (a study of ten combinations: the largest and the smallest of its results
  in the 3D view, the plot and Properties, each with the combination it comes from),
  `DesignCode.dc.html` (the Design tab's ribbon, the project's design code in Properties, and what
  is ready to check on the model), `MemberDesign.dc.html` and `MemberDesignAisc.dc.html` (a
  member's buckling lengths on the model, in Properties and in the Member design table, to
  EN 1993-1-1 and to AISC 360-22) and `DesignPanels.dc.html` (Properties of a material and of a
  section, the list of steel grades, and a member whose length is still to type). Each draws
  itself in any of the four looks, Daylight, Drafting, Graphite and Midnight, from the theme
  table in its script.
- **reference/**: pictures of every screen in every look, 1440 × 900 (the dialog 960 × 640).
  Each pull request that changes the window shows the real app beside these.
- **tools/**:
  - `design_tokens.py` writes `src/flexus/gui/themes/tokens.py`, the looks' values, from the
    mockups (`Diagrams.dc.html`'s theme table is Main's with a force diagram's two colours,
    `diagPos` and `diagNeg`, added; `Undo.dc.html`'s adds their greyed colours, `diagPosStale` and `diagNegStale`;
    `Tables.dc.html`'s adds the danger colours and a table's sizes; `Search.dc.html`'s adds the ring round a
    focused field, `accentRing`; its footer's two arrow keys are the icons `keyUp` and `keyDown`) and the 3D render script, each look's miniature for its card in Settings and
    the Settings dialog's lists, and `icons.py`, the screens' icons, the Flexus mark and
    the Settings dialog's sections, from the mockups, so the app never retypes one.
    `tests/test_themes.py` fails if they disagree.
  - `app_screenshots.py` draws the real app's window at the mockups' size and scale, in
    every look, on the Results tab beside the mockup's screen, which shows that tab, and on
    Home, the tab it opens on, for a pull request to show. It needs the app's Qt extra:
    `uv run python docs/design/tools/app_screenshots.py OUT --solve --pick member:1`.
    `--screen settings` draws the Settings dialog instead, beside the mockup's dialog
    (`--match` with Match Windows on, `--scale 1.25` at 125 %, `--diff` how far apart they
    are, and `--references DIR` for pictures of the mockup this folder hasn't). It also
    draws the Browser's card beside the mockup's, with how far apart they are
    (`browser-compare-<look>.png`): `--expand Sections,Loads` opens those groups, `--study
    modal` makes a study current, `--browser-rows Main` (or `Dynamics`, `Multibody`) gives
    the Browser that mockup's own rows, and `--states` draws it running, with a study
    skipped, refused or out of date, filtered, under the pointer and with the keyboard's
    ring (`browser-states-<look>.png`). `--screen solid` draws the footbridge as the Solid and
    SolidStress boards show it, beside them, `--screen loads` as the LoadCases, Combinations
    and Envelope boards do, and `--screen design` it and the office frame as the DesignCode,
    MemberDesign and MemberDesignAisc boards do, beside those whose pictures `reference/` or
    `--references DIR` has (`loadcases-<look>.webp` and so on).
  - `browser_rows.py` reads a mockup's Browser, its `<nav aria-label="Browser">`, as the
    app's rows (`flexus.app.browser.Row`), so the Browser's tests and the screenshots draw
    the mockups' own rows, read rather than retyped: `python
    docs/design/tools/browser_rows.py Main` prints them.
  - `render_mockups.py` and `resolve.js` draw the reference pictures, with headless Microsoft
    Edge and Node; `--scale 1.25` draws them as a screen at 125 % shows them.
  - `flexus_renders.py` draws the 3D pictures inside the mockups, with PyVista. It is kept as
    it was when it drew them.
  - `theme_previews.py` makes the pictures the theme cards of Settings show,
    `src/flexus/gui/themes/previews/<look>.png`, from `flexus_renders.py`'s 3D pictures:
    `python docs/design/tools/theme_previews.py --renders DIR`.

To change the design: edit the mockup, run `python docs/design/tools/design_tokens.py`,
redraw the reference pictures, and commit them together.
