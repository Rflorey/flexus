"""The four looks: taken from the mockups, readable, and with fonts that ship and cover the text."""
import fnmatch
import hashlib
import html
import importlib.util
import math
import re
import shutil
import struct
import tomllib
from pathlib import Path

import pytest
import ttf

from flexus.gui import themes
from flexus.gui.themes import Color, css
from flexus.gui.themes import icons as icon_table

REPO = Path(__file__).resolve().parents[1]
DESIGN = REPO / "docs" / "design"
TOKENS = REPO / "src" / "flexus" / "gui" / "themes" / "tokens.py"
ICONS = TOKENS.with_name("icons.py")
FONTS = REPO / "src" / "flexus" / "gui" / "themes" / "fonts"
PREVIEWS = FONTS.parent / "previews"
TEXT, GRAPHIC = 4.5, 3.0  # WCAG 2 AA: text, and icons, lines and other marks that carry meaning
LOOKS = [themes.theme(n) for n in themes.NAMES]


def design_tokens():
    spec = importlib.util.spec_from_file_location("design_tokens",
                                                  DESIGN / "tools" / "design_tokens.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------- the tokens


def test_the_tokens_are_what_the_design_gives():
    """tokens.py is written from docs/design, never by hand: rerun the script after a change."""
    tool = design_tokens()
    assert TOKENS.read_text(encoding="utf-8") == tool.module_text(tool.extract(),
                                                                  tool.extract_settings()), \
        "tokens.py differs from docs/design: run docs/design/tools/design_tokens.py"


def test_the_icons_are_what_the_design_gives():
    """icons.py is written from docs/design too: the screens' icon table, the Flexus mark and
    the Settings dialog's sections."""
    tool = design_tokens()
    assert ICONS.read_text(encoding="utf-8") == tool.icons_text(tool.extract_icons()), \
        "icons.py differs from docs/design: run docs/design/tools/design_tokens.py"


def test_the_icon_table():
    """The three screens' icons, each SVG path data on the 20 by 20 grid, their camera
    buttons, and the Settings dialog's sections in its order."""
    assert len(icon_table.ICONS) > 90
    for name, path in icon_table.ICONS.items():
        assert re.fullmatch(r"[MLHVCSQTAZmlhvcsqtaz0-9., -]+", path) and path[0] == "M", name
    assert [s[0] for s in icon_table.SETTINGS_SECTIONS] == [
        "General", "Appearance", "Units", "Solvers", "Files", "Assistant", "AI agents",
        "Shortcuts"]
    assert icon_table.MARK["stroke"] == 1.8 and len(icon_table.MARK["dot"]) == 3
    assert list(icon_table.VIEWS) == ["Front", "Top", "Right"]
    for icon, face, opacity in icon_table.VIEWS.values():
        assert icon in icon_table.ICONS and face in icon_table.ICONS and 0 < opacity < 1


def design_copy(tmp_path):
    """A copy of the mockups, to change: the folder design_tokens.py reads them from."""
    copy = tmp_path / "design"
    (copy / "mockups").mkdir(parents=True)
    for page in (DESIGN / "mockups").glob("*.dc.html"):
        (copy / "mockups" / page.name).write_bytes(page.read_bytes())
    return copy


def changed(design, pages, old, new):
    """``old`` made ``new`` in each of the mockups ``pages``, where it is once."""
    for page in pages:
        path = design / "mockups" / f"{page}.dc.html"
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, page
        path.write_text(text.replace(old, new), encoding="utf-8", newline="")


SQUARE = 'rx="{{ t.markR }}" fill="{{ t.accent }}"></rect>'
DOT = '<circle cx="6.5" cy="15.5" r="1.6" fill="{{ t.onAccent }}"></circle>'
EVERY = ("Main", "Dynamics", "Multibody", "Settings")


@pytest.mark.parametrize(("pages", "old", "new"), [
    (EVERY, SQUARE, 'rx="3" fill="{{ t.text }}"></rect>'),
    (("Settings",), SQUARE, 'rx="3" fill="{{ t.text }}"></rect>'),
    (EVERY, DOT, DOT.replace("t.onAccent", "t.accent")),
    (("Settings",), DOT, DOT.replace("t.onAccent", "t.accent")),
    (EVERY, DOT, DOT + '<circle cx="14" cy="14" r="2" fill="{{ t.onAccent }}"></circle>'),
    (EVERY, 'stroke-linecap="round" stroke-linejoin="round"></path><circle',
     'stroke-linecap="square" stroke-linejoin="round"></path><circle'),
], ids=["square", "square-in-settings", "dot", "dot-in-settings", "more", "caps"])
def test_the_mark_must_be_drawn_as_the_app_draws_it(tmp_path, pages, old, new):
    """The app draws the Flexus mark (flexus.gui.qt.icons.paint_mark) on a square of the
    accent, its corners markR, with the F and its dot in onAccent, round-capped, and nothing
    more: drawn otherwise, by the screens or by the Settings dialog alone, the script stops
    rather than writing a mark the app would draw differently."""
    tool = design_tokens()
    design = design_copy(tmp_path)
    assert tool.extract_icons(design) == tool.extract_icons()
    changed(design, pages, old, new)
    with pytest.raises(ValueError, match="Flexus mark"):
        tool.extract_icons(design)


def test_the_camera_buttons_must_be_drawn_alike_on_every_screen(tmp_path):
    tool = design_tokens()
    design = design_copy(tmp_path)
    old = '<path d="{{ ic.faceTop }}" fill="currentColor" fill-opacity="0.35"'
    changed(design, ("Dynamics",), old, old.replace("0.35", "0.5"))
    with pytest.raises(ValueError, match="camera buttons"):
        tool.extract_icons(design)


def test_the_settings_sections_must_each_have_a_name_an_icon_and_its_filled_part(tmp_path):
    tool = design_tokens()
    design = design_copy(tmp_path)
    changed(design, ("Settings",), "['Files', 'M3 5.5h5l1.5 2H17v8H3z', '']",
            "['Files', 'M3 5.5h5l1.5 2H17v8H3z']")
    with pytest.raises(ValueError, match="section"):
        tool.extract_icons(design)


def test_the_looks_and_their_names():
    assert themes.NAMES == ("daylight", "drafting", "graphite", "midnight")
    assert [(t.label, t.scheme) for t in LOOKS] == [
        ("Daylight", "light"), ("Drafting", "light"), ("Graphite", "dark"), ("Midnight", "dark")]
    assert themes.themes() == tuple(LOOKS)
    assert themes.theme("graphite") is themes.theme("graphite")


def test_every_look_has_the_same_tokens():
    first = LOOKS[0]
    for look in LOOKS[1:]:
        assert set(look.window) == set(first.window), look.name
        assert set(look.dialog) == set(first.dialog), look.name
        # only the light looks outline the model, as their pale colours need it
        assert set(look.scene) | {"outline"} == set(first.scene), look.name
    for look in LOOKS:
        assert ("outline" in look.scene) == (look.scheme == "light"), look.name


@pytest.mark.parametrize("look", LOOKS, ids=lambda t: t.name)
def test_every_colour_parses(look):
    for group in (look.window, look.dialog, look.scene, look.scene["body"]):
        for key, value in group.items():
            values = value if isinstance(value, tuple) else (value,)
            for v in values:
                if isinstance(v, str) and ("#" in v or "rgb" in v):
                    found = themes.colors_in(v)
                    assert found, f"{look.name}.{key}: no colour found in {v!r}"
                    # every # and rgb( in the value was read as a colour
                    assert len(found) == v.count("#") + v.count("rgb"), f"{look.name}.{key}"


@pytest.mark.parametrize("look", LOOKS, ids=lambda t: t.name)
def test_the_3d_view_follows_the_look(look):
    scene = look.scene
    assert scene["light"] == (look.scheme == "light")
    name, low, high = scene["cmap"]
    assert name == look.window["colormap"].split()[0]
    assert name.capitalize() == look.dialog["cmapName"]
    assert 0 <= low < high <= 1
    bottom, top = scene["bg"]
    assert Color.parse(bottom)
    if top is None:  # Drafting's flat paper, with its grid
        assert scene["grid"] and look.window["vpGrid"] == scene["grid"]
    stops = [c.hex for c in themes.colors_in(look.window["vpBg"])]
    assert stops == [c.upper() for c in ([bottom] if top is None else [top, bottom])]
    assert scene["accent"] == look.window["accent"] and scene["ghost"] == look.window["ghost"]


def test_the_defaults_for_windows_light_and_dark_mode():
    assert themes.for_scheme("light").name == "daylight"
    assert themes.for_scheme("dark").name == "graphite"
    assert themes.for_scheme("light", light="drafting").name == "drafting"
    assert themes.for_scheme("dark", dark="midnight").name == "midnight"
    with pytest.raises(ValueError, match="a light look, not a dark one"):
        themes.for_scheme("dark", dark="daylight")
    with pytest.raises(ValueError, match="'light' or 'dark'"):
        themes.for_scheme("dim")
    with pytest.raises(ValueError, match="no look 'paper'"):
        themes.theme("paper")


# ------------------------------------------------------------------- colours


def test_colours_parse_as_css_reads_them():
    assert Color.parse("#2563EB") == Color(0x25, 0x63, 0xEB)
    assert Color.parse("#fff") == Color(255, 255, 255)
    assert Color.parse("#00000080").a == pytest.approx(128 / 255)
    assert Color.parse("rgba(14,21,39,.72)") == Color(14, 21, 39, 0.72)
    assert Color.parse("rgb(1, 2, 3)") == Color(1, 2, 3)
    assert Color.parse("transparent").a == 0
    for bad in ("#12", "rgba(1,2)", "rgba(256,0,0,1)", "rgba(1,2,3,1.5)", "blue", ""):
        with pytest.raises(ValueError):
            Color.parse(bad)


def test_laying_a_colour_over_another():
    white, black = Color(255, 255, 255), Color(0, 0, 0)
    assert Color(0, 0, 0, 0.5).over(white) == Color(128, 128, 128)
    assert Color(10, 20, 30).over(white) == Color(10, 20, 30)
    assert Color.parse("transparent").over(black) == black
    assert Color(255, 0, 0, 0.5).over(Color(0, 0, 0, 0)).a == 0.5


def test_contrast_is_measured_as_wcag_does():
    white, black = Color(255, 255, 255), Color(0, 0, 0)
    assert white.contrast(black) == pytest.approx(21)
    assert black.contrast(white) == pytest.approx(21)
    assert Color.parse("#777777").contrast(white) == pytest.approx(4.48, abs=0.01)
    assert Color.parse("#2563EB").contrast(white) == pytest.approx(5.17, abs=0.01)


def test_backdrops_of_gradients_and_layers():
    day, night = themes.theme("daylight"), themes.theme("midnight")
    assert day.backdrops("vpBg") == (Color.parse("#FFFFFF"), Color.parse("#E4E9F0"))
    assert day.backdrops("rootBg") == (Color.parse("#EEF1F5"),)
    base = Color.parse("#080C17")
    glows = night.backdrops("rootBg")
    assert base in glows and Color.parse("rgba(34,211,238,.10)").over(base) in glows
    assert themes.theme("daylight").backdrops("statusBg") == ()  # transparent: the canvas shows


# ------------------------------------------------------------------- reading the screens


def canvas(t):
    return t.backdrops("rootBg")


def over_each(t, key, bases):
    return [t.color(key).over(b) for b in bases]


def window_pairs(t):
    """(foreground, background, what, minimum) for every pairing the screens draw."""
    cards = over_each(t, "cardBg", canvas(t))
    status = over_each(t, "statusBg", canvas(t)) if t.backdrops("statusBg") else canvas(t)
    tab = over_each(t, "tabOnBg", canvas(t))
    surfaces = {
        "canvas": canvas(t), "status bar": status, "card": cards, "panel": [t.color("panel")],
        "panel alt": [t.color("panelAlt")],
        "field": [f for c in cards for f in over_each(t, "field", [c])],
        "selected row": [s for c in cards for s in over_each(t, "accentSoft", [c])],
        # The 3D view's overlays, over its background: they sit clear of the model. Over the
        # model itself, Midnight's frosted glass does the work (a blur dims thin bright
        # members to the dark behind them), so that is checked where the blur is drawn.
        "overlay": over_each(t, "ovBg", t.backdrops("vpBg")),
    }
    for where, backs in surfaces.items():
        for fg in ("text", "muted"):
            for back in backs:
                yield t.color(fg), back, f"{fg} on {where}", TEXT
    for where in ("card", "panel"):
        for back in surfaces[where]:
            yield t.color("accent"), back, f"accent text on {where}", TEXT
            for mark in ("faint", "accent", "series2", "plotRef", "warning"):
                yield t.color(mark), back, f"{mark} marks on {where}", GRAPHIC
    for back in tab:
        yield t.color("tabOnFg"), back, "the active tab", TEXT
    for back in surfaces["selected row"]:  # icon tiles; see the test that they hold no text
        yield t.color("accent"), back, "accent icons on the soft accent", GRAPHIC
    for back in surfaces["status bar"]:
        yield t.color("warning"), back, "the status bar's warning icon", GRAPHIC
    yield t.color("onAccent"), t.color("accent"), "text on the accent", TEXT
    yield t.color("onWarning"), t.color("warning"), "text on a warning badge", TEXT


def dialog_pairs(t):
    """The same for the Settings dialog's own surfaces."""
    backs = t.backdrops("dlgBg")
    surfaces = {"dialog": backs, "title bar": over_each(t, "titleBg", backs),
                "nav": over_each(t, "navBg", backs), "footer": over_each(t, "footBg", backs)}
    surfaces["selected nav item"] = [s for n in surfaces["nav"]
                                     for s in over_each(t, "accentSoft", [n])]
    for where, backs_ in surfaces.items():
        for fg in ("text", "muted"):
            for back in backs_:
                yield t.color(fg), back, f"{fg} on the dialog's {where}", TEXT
    for back in surfaces["footer"]:
        yield t.color("accentText"), back, "Reset to defaults", TEXT
    for back in surfaces["selected nav item"]:
        yield t.color("accentText"), back, "the selected section's icon", GRAPHIC


@pytest.mark.parametrize("look", LOOKS, ids=lambda t: t.name)
def test_everything_drawn_stands_out_enough(look):
    pairs = [*window_pairs(look), *dialog_pairs(look)]
    assert len({what for _, _, what, _ in pairs}) == 45  # every kind of pairing is checked
    failing = sorted({(what, round(fg.contrast(bg), 2), bg.hex)
                      for fg, bg, what, need in pairs if fg.contrast(bg) < need})
    assert not failing, f"{look.name}: too little contrast for {failing}"


def test_accent_on_the_soft_accent_is_only_ever_an_icon():
    """The accent on the soft accent is checked as an icon (3:1). Text there would need 4.5:1,
    which Daylight (4.35) and Drafting (4.44) don't reach, so the mockups must not have any."""
    tiles = 0
    for page in (DESIGN / "mockups").glob("*.dc.html"):
        src = page.read_text(encoding="utf-8")
        for m in re.finditer(r'<(\w+)[^>]*style="([^"]*)"[^>]*>', src):
            style = m.group(2)
            if "background:{{ t.accentSoft }}" in style and re.search(
                    r"(?<![-\w])color:\{\{ t\.accent \}\}", style):
                inner = src[m.end():src.index(f"</{m.group(1)}>", m.end())]
                text = re.sub(r"<[^>]+>", "", re.sub(r"<svg.*?</svg>", "", inner, flags=re.S))
                assert not text.strip(), \
                    f"{page.name}: text {text.strip()!r} in accent on accentSoft"
                tiles += 1
    assert tiles >= 3


# ------------------------------------------------------------------- fonts


def sources():
    return {f["file"]: f for f in themes.fonts()}


def test_the_bundled_fonts_are_the_releases_they_name():
    files = {p.name for p in FONTS.glob("*.ttf")}
    assert files == set(sources()), "fonts/SOURCES.json and the .ttf files disagree"
    for name, entry in sources().items():
        data = themes.font_file(name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], name
        assert ttf.family(data) == entry["family"], name
        assert list(ttf.weights(data)) == entry["weights"], name
        assert entry["from"]["url"].startswith("https://github.com/"), name


def test_every_font_carries_its_licence():
    licences = {p.name for p in (FONTS / "licenses").glob("*.txt")}
    used = {entry["licence"] for entry in sources().values()}
    assert used == licences
    for name in licences:
        text = (FONTS / "licenses" / name).read_text(encoding="utf-8")
        assert text.startswith("Copyright"), name
        assert "SIL Open Font License, Version 1.1" in text, name


def mockup_fonts():
    """{family: {weights}} from the Google Fonts link each mockup loads."""
    wanted = {}
    for page in (DESIGN / "mockups").glob("*.dc.html"):
        link = re.search(r'href="https://fonts\.googleapis\.com/css2\?([^"]+)"',
                         page.read_text(encoding="utf-8"))
        for family in html.unescape(link.group(1)).split("&"):
            m = re.fullmatch(r"family=([^:]+):wght@([\d;]+)", family)
            if m:
                name = m.group(1).replace("+", " ")
                wanted.setdefault(name, set()).update(int(w) for w in m.group(2).split(";"))
    return wanted


def test_every_family_and_weight_the_mockups_use_is_bundled():
    wanted = mockup_fonts()
    assert set(wanted) == {"Inter", "IBM Plex Sans", "IBM Plex Mono", "JetBrains Mono",
                           "Space Grotesk"}
    have = {}
    for entry in sources().values():
        low, high = entry["weights"][0], entry["weights"][-1]
        have.setdefault(entry["family"], []).append((low, high))
    for family, weights in wanted.items():
        for w in sorted(weights):
            assert any(low <= w <= high for low, high in have.get(family, [])), \
                f"{family} {w} isn't bundled"


#: Characters the mockups draw that no bundled font has: the window falls back to the system's.
SYSTEM_GLYPHS = {"\u25b8"}


def mockup_characters():
    """Every character the mockups put on screen, as text or as a label people hear."""
    found = set()
    for page in (DESIGN / "mockups").glob("*.dc.html"):
        src = page.read_text(encoding="utf-8")
        body = re.sub(r"<style>.*?</style>", "", src[src.index("<x-dc>"):src.index("</x-dc>")],
                      flags=re.S)
        for text in re.findall(r">([^<>]+)<", body) + re.findall(
                r'(?:aria-label|title|alt)="([^"]*)"', body):
            found |= set(html.unescape(re.sub(r"\{\{[^}]*\}\}", "", text)))
    return {c for c in found if c.isprintable()}


def test_every_character_the_mockups_show_has_a_bundled_glyph_in_every_look():
    chars = mockup_characters() | {chr(c) for c in range(0x20, 0x7F)}
    assert {"λ", "σ", "±", "≈", "∞", "−", "²", "°"} <= chars
    # the small arrow of "Loads ▸ Loads" in the command search: none of the bundled fonts has
    # it, so the window takes it from the system's symbol font, as the mockups' browser does
    assert SYSTEM_GLYPHS <= chars
    chars -= SYSTEM_GLYPHS
    glyphs = {}
    for name, entry in sources().items():
        glyphs.setdefault(entry["family"], set()).update(
            ttf.codepoints(themes.font_file(name).read_bytes()))
    for family in themes.COMPLETE:
        missing = sorted(c for c in chars if ord(c) not in glyphs[family])
        assert not missing, f"{family} is listed as complete, but has no glyph for {missing}"
    for look in LOOKS:
        for role in ("ui", "mono", "head"):
            families = look.families(role)
            covered = set().union(*(glyphs.get(f, set()) for f in families))
            missing = sorted(c for c in chars if ord(c) not in covered)
            assert not missing, f"{look.name} {role} {families} has no glyph for {missing}"


def test_each_look_asks_for_its_own_fonts_first():
    expected = {
        "daylight": ("Inter", "JetBrains Mono", "Inter"),
        "drafting": ("IBM Plex Sans", "IBM Plex Mono", "IBM Plex Sans"),
        "graphite": ("Inter", "JetBrains Mono", "Inter"),
        "midnight": ("Inter", "JetBrains Mono", "Space Grotesk"),
    }
    for look in LOOKS:
        assert tuple(look.families(r)[0] for r in ("ui", "mono", "head")) == expected[look.name]
    # IBM Plex Mono has no Greek, so a complete family follows it; Space Grotesk has Inter
    # behind it already, and IBM Plex Sans is complete itself
    assert themes.theme("drafting").families("mono") == (
        "IBM Plex Mono", "Cascadia Mono", "Consolas", "JetBrains Mono")
    assert themes.theme("midnight").families("head") == ("Space Grotesk", "Inter", "Segoe UI")
    assert themes.theme("drafting").families("ui") == ("IBM Plex Sans", "Segoe UI")


def test_the_package_ships_the_fonts_licences_and_previews():
    """An editable install reads src/ directly, so only the package-data rule decides whether
    a wheel carries these files: check the rule matches every one, the looks' pictures that
    Settings shows too."""
    config = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = config["tool"]["setuptools"]["package-data"]["flexus.gui.themes"]
    package = FONTS.parent
    for folder in (FONTS, package / "previews"):
        files = [p.relative_to(package).as_posix() for p in folder.rglob("*") if p.is_file()]
        assert files, folder
        for f in files:
            assert any(fnmatch.fnmatch(f, pattern) for pattern in patterns), f"{f} isn't packaged"


# ------------------------------------------------------------------- the CSS the window draws


@pytest.mark.parametrize("look", LOOKS, ids=themes.NAMES)
def test_every_css_value_the_window_draws_reads(look):
    """Each background, shadow, corner, border and label case of each look is one of the
    forms css reads, so a change to the design that the app can't draw fails here."""
    for key in ("rootBg", "vpBg", "cardBg", "mainBg", "statusBg", "field", "ovBg", "tabOnBg",
                "dlgBg", "titleBg", "navBg", "footBg"):
        css.background(look.token(key))
    for key in ("cardShadow", "ovShadow", "runShadow", "tabOnShadow"):
        css.shadows(look.token(key))
    for key in ("ribR", "tabOnR"):
        assert len(css.radii(look.token(key))) == 4
    assert len(css.widths(look.token("ribBw"))) == 4
    css.rule(look.token("statusRule"))
    assert css.label_case(look) in ("upper", "small-caps")


def test_css_lengths_and_the_shorthands_of_four():
    assert css.length("8px") == 8 and css.length("0") == 0 and css.length("-1px") == -1
    for wrong in ("8", "8em", "px"):
        with pytest.raises(ValueError):
            css.length(wrong)
    assert css.radii("8px 8px 0 0") == (8, 8, 0, 0) and css.radii("999px") == (999,) * 4
    assert css.widths("1px 0") == (1, 0, 1, 0) and css.widths("1px 2px 3px") == (1, 2, 3, 2)


def test_corners_too_large_for_their_box_are_scaled_down_as_css_does():
    assert css.clamp((999,) * 4, 80, 32) == (16,) * 4  # Midnight's tab: a pill
    assert css.clamp((8, 8, 0, 0), 80, 34) == (8, 8, 0, 0)
    assert css.clamp((20, 20, 20, 20), 30, 100) == (15,) * 4


def test_css_shadows_and_rules():
    [inset] = css.shadows("inset 0 -2px 0 #0F766E")  # Drafting's tab's foot
    assert inset.inset and (inset.x, inset.y, inset.blur) == (0, -2, 0)
    ring, glow = css.shadows("0 0 0 1px rgba(34,211,238,.25), 0 4px 14px rgba(34,211,238,.22)")
    assert (ring.spread, ring.blur, glow.y, glow.blur) == (1, 0, 4, 14)
    assert glow.color == Color(34, 211, 238, 0.22)
    assert css.shadows("none") == () and css.rule("none") is None
    assert css.rule("1px solid #D3CEC3") == css.Rule(1.0, Color.parse("#D3CEC3"))


def test_css_gradients():
    bg = css.background("linear-gradient(180deg, #FFFFFF 0%, #E4E9F0 100%)")
    [line] = bg.layers
    assert line.angle == 180 and [s.at for s in line.stops] == [0, 1] and bg.color is None
    glows = css.background(themes.theme("midnight").token("rootBg"))
    assert [type(layer) for layer in glows.layers] == [css.Radial] * 2
    assert glows.color == Color.parse("#080C17")
    first = glows.layers[0]
    assert (first.rx, first.ry, first.cx, first.cy) == (1200, 560, 0.08, -0.12)
    assert [s.at for s in first.stops] == [0, 0.6]
    [even] = css.background("linear-gradient(90deg, #000, #888, #FFF)").layers
    assert [s.at for s in even.stops] == [0, 0.5, 1]  # stops with no place, spread evenly
    assert css.background("transparent").clear and css.background("none").clear
    for wrong in ("url(x.png)", "#FFF, #000", "radial-gradient(circle, #FFF, #000)"):
        with pytest.raises(ValueError):
            css.background(wrong)


def test_css_gradient_stops_the_app_cant_draw_are_refused():
    """CSS draws two stops at one place as a hard edge, a stop placed before the one ahead
    of it as moved up to it, and stops beyond 0 and 100 % past the box's edges; the app's
    painter draws none of these as CSS does, so a design that used them would fail here."""
    for wrong in ("linear-gradient(90deg, #FF0000 50%, #0000FF 50%)",
                  "linear-gradient(90deg, #FF0000 60%, #0000FF 20%)",
                  "linear-gradient(90deg, #FF0000 -50%, #0000FF 150%)",
                  "linear-gradient(90deg, #FF0000, #00FF00 0%, #0000FF)",
                  "radial-gradient(100px 50px at 50% 50%, #FFFFFF 0%, #000000 120%)"):
        with pytest.raises(ValueError, match="stops"):
            css.background(wrong)
    [line] = css.background("linear-gradient(90deg, #FF0000 20%, #00FF00, #0000FF 80%)").layers
    assert [s.at for s in line.stops] == pytest.approx([0.2, 0.5, 0.8])


# ------------------------------------------------------------------- Settings ▸ Appearance

SETTINGS_PAGE = DESIGN / "mockups" / "Settings.dc.html"


def test_the_settings_lists_are_the_mockups():
    """tokens.SETTINGS is the 3D view's lists in Settings.dc.html: each list's first item,
    the look's own, the colour scale's naming the look's map, then the others."""
    from flexus.gui.themes.tokens import SETTINGS

    assert SETTINGS == {"scale_default": "Theme default · {}",
                        "scales": ("Viridis", "Cividis", "Plasma", "Turbo", "Rainbow"),
                        "background_default": "Theme default",
                        "backgrounds": ("White, for reports", "Black")}
    page = html.unescape(SETTINGS_PAGE.read_text(encoding="utf-8"))
    options = [SETTINGS["scale_default"].format("{{ t.cmapName }}"), *SETTINGS["scales"],
               SETTINGS["background_default"], *SETTINGS["backgrounds"]]
    assert "".join(f"<option>{o}</option>" for o in options[:6]) in page
    assert "".join(f"<option>{o}</option>" for o in options[6:]) in page


def test_the_3d_views_lists_must_start_with_the_looks_own():
    """The script stops rather than take a list it can't read: one without the look's own
    first, or not under its caption."""
    tool = design_tokens()
    page = SETTINGS_PAGE.read_text(encoding="utf-8")
    assert tool.settings_lists(page) == tool.extract_settings()
    for old, new in (("<option>Theme default · {{ t.cmapName }}</option>", ""),
                     ("<option>Theme default</option><option>White", "<option>White")):
        assert page.count(old) == 1
        with pytest.raises(ValueError, match="look's own"):
            tool.settings_lists(page.replace(old, new))
    with pytest.raises(ValueError, match="no list called 'Background'"):
        tool.settings_lists(page.replace(">Background</span>", ">Backdrop</span>"))


def test_the_light_and_dark_lists_must_offer_their_modes_looks(tmp_path):
    """Settings.dc.html's Light and Dark lists, which the app fills from the looks, must
    offer the light and the dark looks, by name: the script stops otherwise."""
    tool = design_tokens()
    design = design_copy(tmp_path)
    (design / "tools").mkdir()
    shutil.copy(DESIGN / "tools" / "flexus_renders.py", design / "tools")
    assert tool.extract(design) == tool.extract()
    changed(design, ("Settings",), "<option>Graphite</option><option>Midnight</option>",
            "<option>Graphite</option><option>Drafting</option>")
    with pytest.raises(ValueError, match="Dark list"):
        tool.extract(design)


def test_every_look_has_a_preview_of_the_same_tokens():
    """Each card's miniature window, from minis(): its colours, which parse, and the gaps
    between its panels and their corners, in px."""
    keys = {"bg", "title", "panel", "line", "sel", "accent", "gap", "rad"}
    for look in LOOKS:
        assert set(look.preview) == keys, look.name
        for key in keys - {"gap", "rad"}:
            assert themes.colors_in(look.preview[key]), (look.name, key)
        assert look.preview["gap"] >= 0 and look.preview["rad"] >= 0
    assert [look.preview["accent"] for look in LOOKS] == [look.window["accent"] for look in LOOKS]
    assert themes.theme("midnight").preview["title"] == "transparent"


def test_the_colour_scales_and_backgrounds():
    """§4.7, §4.8, D6: each scale by the name kept, its words and its part of a matplotlib
    map, the design's for a look's own, the classic blue to red for Rainbow; the flat
    backgrounds, their words and colours."""
    assert themes.THEME_DEFAULT == "theme"
    assert list(themes.SCALES.items()) == [
        ("viridis", ("Viridis", ("viridis", 0.0, 1.0))),
        ("cividis", ("Cividis", ("cividis", 0.0, 1.0))),
        ("plasma", ("Plasma", ("plasma", 0.12, 1.0))),
        ("turbo", ("Turbo", ("turbo", 0.08, 0.95))),
        ("rainbow", ("Rainbow", ("jet", 0.11, 0.89)))]
    assert list(themes.BACKGROUNDS.items()) == [("white", ("White, for reports", "#FFFFFF")),
                                                ("black", ("Black", "#000000"))]
    assert themes.BACKGROUND_DEFAULT == "Theme default"
    assert [themes.scale_label(look) for look in LOOKS] == [
        "Theme default · Viridis", "Theme default · Cividis", "Theme default · Plasma",
        "Theme default · Turbo"]


#: The 3D view's colours, by look and background, as the spec's table has them (§6.2): its
#: background, the colour it shades to at the top, its ink, its muted words and the surface
#: under the members' labels.
VIEW_COLOURS = {
    ("daylight", "theme"): ("#E4E9F0", "#FFFFFF", "#111827", "#4B5563", "#FFFFFF"),
    ("daylight", "white"): ("#FFFFFF", None, "#111827", "#4B5563", "#FFFFFF"),
    ("daylight", "black"): ("#000000", None, "#E8EAED", "#A9AFB8", "#1E2024"),
    ("drafting", "theme"): ("#F3F1EB", None, "#1C1B18", "#4A473F", "#F7F5F0"),
    ("drafting", "white"): ("#FFFFFF", None, "#1C1B18", "#4A473F", "#FFFFFF"),
    ("drafting", "black"): ("#000000", None, "#E8EAED", "#A9AFB8", "#1E2024"),
    ("graphite", "theme"): ("#121316", "#2C2F35", "#E8EAED", "#A9AFB8", "#1E2024"),
    ("graphite", "white"): ("#FFFFFF", None, "#111827", "#4B5563", "#FFFFFF"),
    ("graphite", "black"): ("#000000", None, "#E8EAED", "#A9AFB8", "#1E2024"),
    ("midnight", "theme"): ("#050913", "#17223D", "#E2E8F0", "#94A3B8", "#0E1527"),
    ("midnight", "white"): ("#FFFFFF", None, "#111827", "#4B5563", "#FFFFFF"),
    ("midnight", "black"): ("#000000", None, "#E2E8F0", "#94A3B8", "#0E1527"),
}
OWN_SCALES = {"daylight": ("viridis", 0.0, 1.0), "drafting": ("cividis", 0.0, 1.0),
              "graphite": ("plasma", 0.12, 1.0), "midnight": ("turbo", 0.08, 0.95)}


#: A force diagram's positive and negative colours in each look, as Diagrams.dc.html's theme
#: table has them, and the look keeps them whatever the background chosen.
DIAGRAM_COLOURS = {"daylight": ("#0F766E", "#EA580C"), "drafting": ("#2F5E9E", "#D9822B"),
                   "graphite": ("#7DD3FC", "#FB7185"), "midnight": ("#818CF8", "#FBBF24")}
#: What is selected is drawn in the look's accent, on any background, as the mockups draw it.
ACCENTS = {"daylight": "#2563EB", "drafting": "#0F766E", "graphite": "#F59E0B",
           "midnight": "#22D3EE"}
#: Members drawn as solids are in the look's member colour, as the Solid mockup draws them.
MEMBERS = {"daylight": "#8E98A5", "drafting": "#9A958B", "graphite": "#A5ABB4",
           "midnight": "#A4B0C3"}
#: A member with a buckling length to look at is in the look's warning colour, as the DesignCode
#: mockup draws it.
WARNINGS = {"daylight": "#B45309", "drafting": "#9A5B00", "graphite": "#FBBF24",
            "midnight": "#FBBF24"}


@pytest.mark.parametrize(("name", "background"), list(VIEW_COLOURS))
def test_the_3d_views_colours_are_the_tables(name, background):
    """D7: the look's own, or flat white or black, drawn on in the look's ink where it suits
    them and else Daylight's or Graphite's; the scale the look's own, or one chosen, in any
    look."""
    look = themes.theme(name)
    wanted = dict(zip(("background", "top", "ink", "muted", "surface"),
                      VIEW_COLOURS[name, background], strict=True))
    positive, negative = DIAGRAM_COLOURS[name]
    assert themes.view_colors(look, "theme", background) == {
        **wanted, "scale": OWN_SCALES[name], "accent": ACCENTS[name], "diag_pos": positive,
        "diag_neg": negative, "solid": MEMBERS[name], "warning": WARNINGS[name]}
    assert themes.view_colors(look, "rainbow", background)["scale"] == ("jet", 0.11, 0.89)
    assert themes.view_colors(look, "plasma", background)["scale"] == ("plasma", 0.12, 1.0)


def test_the_3d_views_colours_refuse_what_isnt_a_choice():
    look = themes.theme("daylight")
    assert themes.view_colors(look) == themes.view_colors(look, "theme", "theme")
    for scale, background in (("jet", "theme"), ("Viridis", "theme"), ("theme", "grey"),
                              ("theme", "White")):
        with pytest.raises(ValueError):
            themes.view_colors(look, scale, background)


def test_each_looks_preview_is_a_png_of_360_by_220():
    """R5.3: a fifth of the design's renders, small enough to ship (as read from the PNG's
    header, with no image library); and preview_file gives each look its own, the file of
    its name, as the folder holds them (review: read through preview_file alone, the four
    looks given one picture passed)."""
    total, pictures = 0, set()
    for name in themes.NAMES:
        data = themes.preview_file(name).read_bytes()
        assert data == (PREVIEWS / f"{name}.png").read_bytes(), name
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR", name
        assert struct.unpack(">II", data[16:24]) == (360, 220), name
        total += len(data)
        pictures.add(data)
    assert len(pictures) == len(themes.NAMES) and total < 250_000


@pytest.mark.parametrize(("family", "size", "reach"), [
    ("Inter", 13, (13, 3)), ("Inter", 12, (12, 3)), ("Inter", 11, (11, 3)),
    ("Inter", 20, (19, 5)), ("IBM Plex Sans", 12.5, (13, 3)), ("IBM Plex Sans", 11.5, (12, 3)),
    ("IBM Plex Sans", 20, (21, 6)), ("Space Grotesk", 20, (20, 6))])
def test_how_far_the_fonts_reach_as_chrome_rounds_it(family, size, reach):
    """§3.3: each font's reach above and below its baseline, from its hhea table, rounded at
    a size to whole px as Chrome rounds it, halves up (IBM Plex Sans's 20.5 and 5.5 at
    20 px): the Settings mockup's text sits in its lines by these."""
    above, below, units = themes.reach(family)
    assert (math.floor(size * above / units + 0.5),
            math.floor(size * below / units + 0.5)) == reach
    with pytest.raises(ValueError):
        themes.reach("Comic Sans MS")
