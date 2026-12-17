# The desktop app's design

The new desktop app is built to look exactly like the mockups here: their layout, sizes,
colours, fonts, icons and wording are its specification.

- **mockups/**: the screens, as pages a browser can show. `Main.dc.html` is the FEA screen,
  then `Dynamics.dc.html`, `Multibody.dc.html` and the `Settings.dc.html` dialog. Each draws
  itself in any of the four looks, Daylight, Drafting, Graphite and Midnight, from the theme
  table in its script.
- **reference/**: pictures of every screen in every look, 1440 × 900 (the dialog 960 × 640).
  Each pull request that changes the window shows the real app beside these.
- **tools/**:
  - `design_tokens.py` writes `src/flexus/gui/themes/tokens.py`, the looks' values, from the
    mockups and the 3D render script, and `icons.py`, the screens' icons, the Flexus mark and
    the Settings dialog's sections, from the mockups, so the app never retypes one.
    `tests/test_themes.py` fails if they disagree.
  - `app_screenshots.py` draws the real app's window at the mockups' size and scale, in
    every look, on the Results tab beside the mockup's screen, which shows that tab, and on
    Home, the tab it opens on, for a pull request to show. It needs the app's Qt extra:
    `uv run python docs/design/tools/app_screenshots.py OUT --solve --pick member:1`.
  - `render_mockups.py` and `resolve.js` draw the reference pictures, with headless Microsoft
    Edge and Node.
  - `flexus_renders.py` draws the 3D pictures inside the mockups, with PyVista. It is kept as
    it was when it drew them.

To change the design: edit the mockup, run `python docs/design/tools/design_tokens.py`,
redraw the reference pictures, and commit them together.
