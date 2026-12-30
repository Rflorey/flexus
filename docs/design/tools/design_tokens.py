"""Write src/flexus/gui/themes/tokens.py and icons.py from the mockups, so the app never
retypes a value.

The four looks come from three places in docs/design:

- the screens' theme table: themes() in mockups/Main.dc.html. Dynamics.dc.html and
  Multibody.dc.html carry the same table, and this script stops if they don't.
  Diagrams.dc.html carries it too, with the colours of a force diagram added (EXTRAS), which
  the app's window tokens then have as well;
- the Settings dialog's own surfaces, the looks' names and their theme cards' miniature
  windows: themes() and minis() in mockups/Settings.dc.html. The tokens it shares with the
  screens must match them, and its Light and Dark lists must offer the looks of each mode;
- the 3D view: THEMES in tools/flexus_renders.py, the script that drew the mockups' 3D
  pictures.

The icons come from the screens' icon table, icons() in Main.dc.html, Dynamics.dc.html and
the others of SCREENS, which must agree where they share a name; the 3D view's camera
buttons, an icon with one of its faces filled in, from the same screens' toolbar, which must
agree too; the Flexus mark from the screens' title bar, which the Settings dialog's must
match, drawn in the colours the app draws it in; and the Settings dialog's sections, with
their icons, from renderVals() in Agents.dc.html, which adds AI agents to Settings.dc.html's,
and in AssistantSettings.dc.html, which adds Assistant to those.
The Settings dialog's lists of colour scales and backgrounds for the 3D view come from its
page, as SETTINGS in tokens.py.

Usage, from the repository: python docs/design/tools/design_tokens.py [--check]
--check writes nothing and fails if tokens.py or icons.py differs from what the design gives.
"""
import ast
import html
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
DESIGN = HERE.parent
TARGET = DESIGN.parent.parent / "src" / "flexus" / "gui" / "themes" / "tokens.py"
ICON_TARGET = TARGET.with_name("icons.py")
LOOKS = ("daylight", "drafting", "graphite", "midnight")
WIDTH = 100

HEADER = '''"""The four looks of the desktop app, as the mockups in docs/design define them.

Written by docs/design/tools/design_tokens.py: don't edit it by hand. Change the design, run
the script, and commit both. tests/test_themes.py fails if the two disagree.

Each look has
- "window": the screens' tokens, under the mockups' own names (colours, fonts, sizes in px);
- "dialog": what the Settings dialog adds, with the look's name and description;
- "preview": the look in small, as its card in the Settings dialog draws it (colours, the
  gaps between its panels and their corners, in px);
- "scene": how the 3D view draws (background, colour scale, ghost, loads, axes, outlines).

SETTINGS has the words of the Settings dialog's lists for the 3D view.
"""

'''
ICON_HEADER = '''"""The desktop app's icons, as the mockups in docs/design draw them.

Written by docs/design/tools/design_tokens.py: don't edit it by hand. Change the design, run
the script, and commit both. tests/test_themes.py fails if the two disagree.

Each icon is SVG path data on a 20 by 20 grid, which the mockups stroke 1.5 px wide, whatever
size they draw it at, with round caps and joins, in the colour of what it stands beside.
"""

'''


# ---------------------------------------------------------------- the mockups' JavaScript

_TOKEN = re.compile(r"""\s*(?:(?P<comment>//[^\n]*)|(?P<str>'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")"""
                    r"""|(?P<num>-?\d+(?:\.\d+)?)|(?P<name>[A-Za-z_$][\w$]*)"""
                    r"""|(?P<punct>[{}:,\[\]]))""")


def _tokens(text):
    pos, out = 0, []
    while text[pos:].strip():
        m = _TOKEN.match(text, pos)
        if not m:
            raise ValueError(f"can't read the theme table near {text[pos:pos + 40]!r}")
        pos = m.end()
        kind = m.lastgroup
        if kind == "comment":
            continue
        value = m.group(kind)
        if kind == "str":
            value = re.sub(r"\\(.)", r"\1", value[1:-1])
        elif kind == "num":
            value = float(value) if "." in value else int(value)
        out.append((kind, value))
    return out


def _value(tokens, i, consts):
    kind, value = tokens[i]
    if kind == "punct" and value == "{":
        obj, i = {}, i + 1
        while tokens[i] != ("punct", "}"):
            key_kind, key = tokens[i]
            if key_kind not in ("name", "str") or tokens[i + 1] != ("punct", ":"):
                raise ValueError(f"unexpected {tokens[i]!r} in the theme table")
            obj[key], i = _value(tokens, i + 2, consts)
            if tokens[i] == ("punct", ","):
                i += 1
        return obj, i + 1
    if kind == "punct" and value == "[":
        items, i = [], i + 1
        while tokens[i] != ("punct", "]"):
            item, i = _value(tokens, i, consts)
            items.append(item)
            if tokens[i] == ("punct", ","):
                i += 1
        return tuple(items), i + 1
    if kind in ("str", "num"):
        return value, i + 1
    if kind == "name":
        if value in consts:
            return consts[value], i + 1
        if value in ("true", "false"):
            return value == "true", i + 1
    raise ValueError(f"unexpected {tokens[i]!r} in the theme table")


def js_table(source, method, start):
    """The object literal that `start` gives inside the component's `method()`."""
    body = source[source.index(method + "() {"):]
    body = body[:body.index("\n  }\n")]
    consts = dict(re.findall(r'const (\w+) = "((?:[^"\\]|\\.)*)";', body))
    text = body[body.index(start) + len(start):]
    text = text[:text.rindex("}") + 1]
    return _value(_tokens(text), 0, consts)[0]


# ---------------------------------------------------------------- the render script

def _py(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List)):
        return tuple(_py(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return {_py(k): _py(v) for k, v in zip(node.keys, node.values, strict=True)}
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "dict" and not node.args):
        return {kw.arg: _py(kw.value) for kw in node.keywords}
    raise ValueError(f"can't read {ast.dump(node)[:60]} in the render script's THEMES")


def render_table(source):
    for node in ast.parse(source).body:
        if (isinstance(node, ast.Assign)
                and [getattr(t, "id", None) for t in node.targets] == ["THEMES"]):
            return _py(node.value)
    raise ValueError("no THEMES in the render script")


# ---------------------------------------------------------------- putting it together

#: What a look's theme card draws its miniature window with, from minis() in Settings.dc.html.
PREVIEW = ("bg", "title", "panel", "line", "sel", "accent", "gap", "rad")
#: The first item of each of the Settings dialog's lists for the 3D view: the look's own, the
#: colour scale's naming the look's colour map.
THEME_DEFAULT = "Theme default"
CMAP_NAME = "{{ t.cmapName }}"
_SELECT = re.compile(r"<select\b[^>]*>(?P<options>.*?)</select>", re.S)
_OPTION = re.compile(r"<option>(?P<text>[^<]*)</option>")

#: The tokens that Diagrams.dc.html's theme table adds to the other screens': a force
#: diagram's positive and negative colours.
EXTRAS = ("diagPos", "diagNeg")
#: What Dimensions.dc.html's theme table adds to the other screens': the colour of the
#: dimension lines, and what lies under their chips, and the shadow of the status bar's menu.
DIM_EXTRAS = ("dimInk", "dimChipBg", "menuShadow")
#: What Tables.dc.html's theme table adds to the other screens': the danger colour of a refused
#: cell, and the sizes of a table's strip, heading, rows and last line.
TABLE_EXTRAS = ("danger", "onDanger", "dangerRing", "tbStripH", "tbHeadH", "tbRowH", "tbFootH")
#: What Undo.dc.html's theme table adds to Diagrams.dc.html's: the greyed colours of a force
#: diagram's two signs, for results that are out of date.
UNDO_EXTRAS = ("diagPosStale", "diagNegStale")
#: What Search.dc.html's, Animate.dc.html's and Animation.dc.html's theme tables add: the ring
#: round a focused field. Animate's also has the dialog's surfaces, which the dialog's table has.
U11_EXTRAS = ("accentRing",)
DIALOG_SURFACES = ("dlgBg", "titleBg", "footBg", "accentText")
#: What Units.dc.html's theme table adds to Settings.dc.html's: the gap between its rows.
UNITS_EXTRAS = ("qGap",)
#: What the section boards' theme tables add to Settings.dc.html's: the fill of a member's
#: section, as its drawing and the 3D view's solids paint it.
SECTION_EXTRAS = ("member",)
#: The section boards' names, which draw the section calculator's icons.
SECTIONS = ("Section", "SectionShape")
#: The boards of the Loads tab, which draw its icons.
LOADS = ("LoadCases", "Combinations")
#: The boards of the Design tab, which draw its icons, and that of its panels alone, without a
#: window round them.
DESIGNS = ("DesignCode", "MemberDesign", "MemberDesignAisc")
PANELS = ("DesignPanels",)
SHARED_WITH_SETTINGS = ("scheme", "ui", "head", "fs", "fsSm", "border", "text", "muted",
                        "faint", "accent", "onAccent", "accentSoft", "field", "markR", "selR",
                        "rBtn", "ctrlH", "lblSize", "lblTf", "lblCaps")


def extract(design=DESIGN):
    """The four looks from the design files, checked against each other."""
    mockups = design / "mockups"
    screens = {}
    for screen in ("Main", "Dynamics", "Multibody"):
        text = (mockups / f"{screen}.dc.html").read_text(encoding="utf-8")
        screens[screen] = js_table(text, "themes", "this._themes = ")
    for screen in ("Dynamics", "Multibody"):
        if screens[screen] != screens["Main"]:
            raise ValueError(f"{screen}.dc.html's theme table differs from Main.dc.html's")
    diagrams = js_table((mockups / "Diagrams.dc.html").read_text(encoding="utf-8"), "themes",
                        "this._themes = ")
    if tuple(diagrams) != tuple(screens["Main"]) or any(
            {k: v for k, v in diagrams[name].items() if k not in EXTRAS} != screens["Main"][name]
            or not all(k in diagrams[name] for k in EXTRAS) for name in diagrams):
        raise ValueError("Diagrams.dc.html's theme table isn't Main.dc.html's with "
                         f"{', '.join(EXTRAS)} added")
    dimensions = js_table((mockups / "Dimensions.dc.html").read_text(encoding="utf-8"), "themes",
                          "this._themes = ")
    if tuple(dimensions) != tuple(screens["Main"]) or any(
            {k: v for k, v in dimensions[name].items() if k not in DIM_EXTRAS}
            != screens["Main"][name] or not all(k in dimensions[name] for k in DIM_EXTRAS)
            for name in dimensions):
        raise ValueError("Dimensions.dc.html's theme table isn't Main.dc.html's with "
                         f"{', '.join(DIM_EXTRAS)} added")
    tables = js_table((mockups / "Tables.dc.html").read_text(encoding="utf-8"), "themes",
                      "this._themes = ")
    if tuple(tables) != tuple(screens["Main"]) or any(
            {k: v for k, v in tables[name].items() if k not in TABLE_EXTRAS}
            != screens["Main"][name] or not all(k in tables[name] for k in TABLE_EXTRAS)
            for name in tables):
        raise ValueError("Tables.dc.html's theme table isn't Main.dc.html's with "
                         f"{', '.join(TABLE_EXTRAS)} added")
    undo = js_table((mockups / "Undo.dc.html").read_text(encoding="utf-8"), "themes",
                    "this._themes = ")
    if tuple(undo) != tuple(screens["Main"]) or any(
            {k: v for k, v in undo[name].items() if k not in EXTRAS + UNDO_EXTRAS}
            != screens["Main"][name] or not all(k in undo[name] for k in EXTRAS + UNDO_EXTRAS)
            or any(undo[name][k] != diagrams[name][k] for k in EXTRAS) for name in undo):
        raise ValueError("Undo.dc.html's theme table isn't Diagrams.dc.html's with "
                         f"{', '.join(UNDO_EXTRAS)} added")
    u11 = {}
    for screen in ("Search", "Animate", "Animation", "TableExport"):
        u11[screen] = js_table((mockups / f"{screen}.dc.html").read_text(encoding="utf-8"),
                               "themes", "this._themes = ")
    for screen, base, added in (("Search", screens["Main"], U11_EXTRAS),
                                ("Animate", screens["Main"], U11_EXTRAS + DIALOG_SURFACES),
                                ("TableExport", tables, ())):
        if tuple(u11[screen]) != tuple(base) or any(
                {k: v for k, v in u11[screen][name].items() if k not in added} != base[name]
                or not all(k in u11[screen][name] for k in added) for name in base):
            raise ValueError(f"{screen}.dc.html's theme table isn't "
                             f"{'Tables' if base is tables else 'Main'}.dc.html's with "
                             f"{', '.join(added) or 'nothing'} added")
    for screen in ("Animate", "Animation"):
        if any(u11[screen][n]["accentRing"] != u11["Search"][n]["accentRing"] for n in LOOKS):
            raise ValueError(f"{screen}.dc.html's accentRing isn't Search.dc.html's")
    units_page = js_table((mockups / "Units.dc.html").read_text(encoding="utf-8"), "themes",
                          "this._themes = ")
    settings_src = (mockups / "Settings.dc.html").read_text(encoding="utf-8")
    settings = js_table(settings_src, "themes", "this._themes = ")
    minis = js_table(settings_src, "minis", "return ")
    later = {screen: js_table((mockups / f"{screen}.dc.html").read_text(encoding="utf-8"),
                              "themes", "this._themes = ")
             for screen in ("Agents", "AgentAsk", "AgentOn", "Assistant", "AssistantStart",
                            "AssistantBudget", "AssistantSettings", *LOADS, *DESIGNS,
                            *PANELS)}
    for screen, table in later.items():
        for name, values in table.items():
            for key, value in values.items():
                for other in (screens["Main"][name], settings[name]):
                    if key in other and other[key] != value:
                        raise ValueError(f"{screen}.dc.html's {name}.{key} isn't the other "
                                         "screens'")
    section = {screen: js_table((mockups / f"{screen}.dc.html").read_text(encoding="utf-8"),
                                "themes", "this._themes = ") for screen in SECTIONS}
    for screen, table in section.items():
        if tuple(table) != tuple(screens["Main"]) or not all(
                k in table[name] for name in table for k in SECTION_EXTRAS + DIM_EXTRAS[:2]):
            raise ValueError(f"{screen}.dc.html's theme table lacks a look or a colour")
        for name, values in table.items():
            for key, value in values.items():
                others = (screens["Main"][name], settings[name], dimensions[name],
                          section["Section"][name])
                if any(key in other and other[key] != value for other in others):
                    raise ValueError(f"{screen}.dc.html's {name}.{key} isn't the other "
                                     "screens'")
    scene = render_table((design / "tools" / "flexus_renders.py").read_text(encoding="utf-8"))
    for table in (screens["Main"], settings, minis, scene):
        if tuple(table) != LOOKS:
            raise ValueError(f"the design files don't list the looks {LOOKS} in that order")
    looks = {}
    for name in LOOKS:
        window = {**screens["Main"][name], **{k: diagrams[name][k] for k in EXTRAS},
                  **{k: dimensions[name][k] for k in DIM_EXTRAS},
                  **{k: tables[name][k] for k in TABLE_EXTRAS},
                  **{k: undo[name][k] for k in UNDO_EXTRAS},
                  **{k: u11["Search"][name][k] for k in U11_EXTRAS},
                  **{k: section["Section"][name][k] for k in SECTION_EXTRAS}}
        dialog = settings[name]
        for key, value in units_page[name].items():
            if key in window and window[key] != value or (
                    key in settings[name] and settings[name][key] != value):
                raise ValueError(f"Units.dc.html's {name}.{key} is {value!r}, the other "
                                 f"screens' is {window.get(key, settings[name].get(key))!r}")
        for screen in ("Animate", "Animation"):
            for key in DIALOG_SURFACES:
                if u11[screen][name][key] != dialog[key]:
                    raise ValueError(f"{screen}.dc.html's {name}.{key} isn't Settings.dc.html's")
        extras = {k: units_page[name][k] for k in UNITS_EXTRAS}
        for key in SHARED_WITH_SETTINGS:
            if dialog[key] != window[key]:
                raise ValueError(f"Settings.dc.html's {name}.{key} is {dialog[key]!r}, "
                                 f"the screens' is {window[key]!r}")
        looks[name] = {
            "label": minis[name]["name"],
            "description": minis[name]["desc"],
            "window": window,
            "dialog": {**{k: v for k, v in dialog.items() if k not in window}, **extras},
            "preview": {k: minis[name][k] for k in PREVIEW},
            "scene": scene[name],
        }
    for scheme, caption in (("light", "Light"), ("dark", "Dark")):
        wanted = [looks[name]["label"] for name in LOOKS if settings[name]["scheme"] == scheme]
        if options(settings_src, caption) != wanted:
            raise ValueError(f"Settings.dc.html's {caption} list doesn't offer the {scheme} "
                             f"looks, {wanted}")
    return looks


def options(settings, caption):
    """The options of the list beside or under the words ``caption`` in Settings.dc.html."""
    found = re.search(rf">\s*{re.escape(caption)}\s*<", settings)
    select = _SELECT.search(settings, found.end()) if found else None
    if select is None:
        raise ValueError(f"Settings.dc.html has no list called {caption!r}")
    return [html.unescape(m["text"]).strip() for m in _OPTION.finditer(select["options"])]


def settings_lists(settings):
    """The Settings dialog's lists for the 3D view, from Settings.dc.html: the colour scales
    after the look's own, whose words name the look's colour map where {} is; the
    backgrounds after the look's own likewise."""
    scales, backgrounds = options(settings, "Result colour scale"), options(settings,
                                                                             "Background")
    if scales[:1] != [f"{THEME_DEFAULT} · {CMAP_NAME}"] or backgrounds[:1] != [THEME_DEFAULT]:
        raise ValueError("Settings.dc.html's lists for the 3D view don't start with the "
                         f"look's own: {THEME_DEFAULT} · {CMAP_NAME}, and {THEME_DEFAULT}")
    return {"scale_default": scales[0].replace(CMAP_NAME, "{}"), "scales": tuple(scales[1:]),
            "background_default": backgrounds[0], "backgrounds": tuple(backgrounds[1:])}


def extract_settings(design=DESIGN):
    """The Settings dialog's lists for the 3D view (settings_lists)."""
    return settings_lists((design / "mockups" / "Settings.dc.html").read_text(encoding="utf-8"))


def _literal(value, indent, used=0):
    """value as Python source starting at column `used` of a line indented `indent`: dicts
    one key a line, strings double-quoted, and no line longer than WIDTH, comma included."""
    pad = " " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        lines = ["{"]
        for k, v in value.items():
            head = f"{pad}    {json.dumps(k)}: "
            lines.append(head + _literal(v, indent + 4, len(head)) + ",")
        return "\n".join(lines) + "\n" + pad + "}"
    if isinstance(value, tuple):
        inner = ", ".join(_literal(v, indent, WIDTH) for v in value)
        return f"({inner}{',' if len(value) == 1 else ''})"
    if isinstance(value, str):
        one = json.dumps(value, ensure_ascii=False)
        if used + len(one) + 1 <= WIDTH:
            return one
        # a long CSS value: adjacent literals, cut after ", " so each piece is a layer or a stop
        pieces, cur = [], ""
        for part in re.split(r"(?<=, )", value):
            if cur and indent + 4 + len(json.dumps(cur + part, ensure_ascii=False)) > WIDTH:
                pieces.append(cur)
                cur = ""
            cur += part
        pieces.append(cur)
        lines = "\n".join(f"{pad}    {json.dumps(p, ensure_ascii=False)}" for p in pieces)
        return "(\n" + lines + "\n" + pad + ")"
    if value is None or isinstance(value, (bool, int, float)):
        return repr(value)
    raise TypeError(f"can't write {value!r}")


def _flat(value):
    """A str, or a tuple of them, as Python source on one line, strings double-quoted."""
    if isinstance(value, tuple):
        return "(" + ", ".join(_flat(v) for v in value) + ("," if len(value) == 1 else "") + ")"
    return json.dumps(value, ensure_ascii=False)


def module_text(looks, settings):
    lines = ["#: The words of the Settings dialog's lists for the 3D view: each list's first item,",
             "#: the look's own (a colour scale's naming the look's colour map where {} is), and",
             "#: those after it.", "SETTINGS = {"]
    for key, value in settings.items():
        line = f"    {json.dumps(key)}: {_flat(value)},"
        if len(line) > WIDTH:
            raise ValueError(f"Settings.dc.html's {key} is too long for a line: {value!r}")
        lines.append(line)
    return (HEADER + "THEMES = " + _literal(looks, 0) + "\n\n" + "\n".join(lines) + "\n}\n")


# ---------------------------------------------------------------- the icons

SCREENS = ("Main", "Dynamics", "Multibody", "Diagrams", "Dimensions", "Tables", "Undo",
           "Search", "Animate", "TableExport", "AgentOn", "AgentAsk", "Assistant", "AssistantStart",
           "AssistantBudget", *LOADS, *DESIGNS)
#: The Flexus mark, all of it: a square, the F stroked, and its dot, and nothing more.
_MARK = re.compile(r'<svg [^>]*aria-label="Flexus"[^>]*>'
                   r'<rect width="20" height="20" rx="(?P<radius>[^"]+)" fill="(?P<square>[^"]+)">'
                   r'</rect><path d="(?P<path>[^"]+)" fill="none" stroke="(?P<ink>[^"]+)" '
                   r'stroke-width="(?P<width>[\d.]+)" stroke-linecap="round" '
                   r'stroke-linejoin="round"></path>'
                   r'<circle cx="(?P<cx>[\d.]+)" cy="(?P<cy>[\d.]+)" r="(?P<r>[\d.]+)" '
                   r'fill="(?P<dot>[^"]+)"></circle></svg>')
#: The colours and corners the app draws the mark in (flexus.gui.qt.icons.paint_mark).
MARK_TOKENS = {"square": "{{ t.accent }}", "radius": "{{ t.markR }}",
               "ink": "{{ t.onAccent }}", "dot": "{{ t.onAccent }}"}
#: A camera button of the 3D view's toolbar: a face of an icon filled in, then the icon.
_VIEW = re.compile(r'aria-label="(?P<view>\w+) view"[^>]*><svg [^>]*>'
                   r'<path d="\{\{ ic\.(?P<face>\w+) \}\}" fill="currentColor" '
                   r'fill-opacity="(?P<opacity>[\d.]+)" stroke="none"></path>'
                   r'<path d="\{\{ ic\.(?P<icon>\w+) \}\}" vector-effect="non-scaling-stroke">'
                   r'</path></svg>')


def _mark(text, where):
    drawn = text.count('aria-label="Flexus"')
    found = {m.groupdict().__repr__(): m.groupdict() for m in _MARK.finditer(text)}
    if len(found) != 1 or sum(1 for _ in _MARK.finditer(text)) != drawn:
        raise ValueError(f"{where} doesn't draw the Flexus mark one way, as a square, the F "
                         "and its dot")
    mark = next(iter(found.values()))
    for part, token in MARK_TOKENS.items():
        if mark[part] != token:
            raise ValueError(f"{where} draws the Flexus mark's {part} in {mark[part]}, but the "
                             f"app draws it in {token}")
    return {"path": mark["path"], "stroke": float(mark["width"]),
            "dot": tuple(float(mark[k]) for k in ("cx", "cy", "r"))}


def _views(text, where, icons):
    """The camera buttons of a screen: by view, (the icon, its face filled in, how opaque)."""
    views = {}
    for m in _VIEW.finditer(text):
        drawn = (m["icon"], m["face"], float(m["opacity"]))
        if views.setdefault(m["view"], drawn) != drawn or not {m["icon"], m["face"]} <= set(icons):
            raise ValueError(f"{where} draws the {m['view']} view's button in a way the app "
                             "can't")
    return views


def _added_sections(base, text, screen, added):
    """The sections of ``screen``'s Settings dialog, ``text``, which adds ``added`` to those
    in ``base``, and changes none."""
    sections = _sections(text)
    if tuple(s for s in sections if s[0] != added) != base:
        raise ValueError(f"{screen}'s sections aren't {added} added to the others'")
    return sections


def _sections(settings):
    """The Settings dialog's sections, from its NAV: (name, icon, the part filled in)."""
    nav = settings[settings.index("const NAV = ") + len("const NAV = "):]
    nav = nav[:nav.index("];") + 1]
    sections = _value(_tokens(nav), 0, {})[0]
    for section in sections:
        if len(section) != 3 or not all(isinstance(part, str) for part in section):
            raise ValueError(f"Settings.dc.html's section {section!r} isn't (name, icon, "
                             "the part of the icon filled in)")
    return sections


#: The arrow keys of the command search's footer, which Search.dc.html draws in place (stroked
#: 2 px, in a key's chip), by the label they carry: the icons keyUp and keyDown.
_KEY_ARROW = re.compile(r'<svg [^>]*stroke-width="2"[^>]*aria-label="(?P<label>Up|Down) arrow">'
                        r'<path d="(?P<path>[^"]+)"></path></svg>')
KEY_ICONS = {"Up": "keyUp", "Down": "keyDown"}


def key_icons(text):
    found = {}
    for m in _KEY_ARROW.finditer(text):
        if found.setdefault(KEY_ICONS[m["label"]], m["path"]) != m["path"]:
            raise ValueError(f"Search.dc.html draws the {m['label']} arrow two ways")
    if set(found) != set(KEY_ICONS.values()):
        raise ValueError("Search.dc.html doesn't draw the Up and Down arrow keys")
    return found


#: An icon's part drawn faintly filled, as the section list draws the solid shapes.
_SHADE = re.compile(r'<path d="\{\{ ic\.(?P<name>\w+) \}\}" fill="currentColor" '
                    r'fill-opacity="(?P<opacity>[\d.]+)" stroke="none"></path>'
                    r'<path d="\{\{ ic\.(?P=name) \}\}" vector-effect')


def section_icons(design, icons):
    """The section boards' icons added to ``icons``, and those of them filled faintly, as
    {name: opacity}."""
    shades = {}
    for screen in SECTIONS:
        text = (design / "mockups" / f"{screen}.dc.html").read_text(encoding="utf-8")
        for name, path in js_table(text, "icons", "return ").items():
            if icons.setdefault(name, path) != path:
                raise ValueError(f"{screen}.dc.html draws the icon {name} differently")
        for m in _SHADE.finditer(text):
            opacity = float(m["opacity"])
            if shades.setdefault(m["name"], opacity) != opacity:
                raise ValueError(f"{screen}.dc.html fills the icon {m['name']} two ways")
    return shades


def extract_icons(design=DESIGN):
    """The icons, the camera buttons, the mark and the Settings dialog's sections, checked
    against each other."""
    mockups = design / "mockups"
    icons, views, mark = {}, None, None
    for screen in SCREENS:
        text = (mockups / f"{screen}.dc.html").read_text(encoding="utf-8")
        for name, path in js_table(text, "icons", "this._icons = ").items():
            if icons.setdefault(name, path) != path:
                raise ValueError(f"{screen}.dc.html draws the icon {name} differently")
        buttons = _views(text, f"{screen}.dc.html", icons)
        if not buttons or (views is not None and buttons != views):
            raise ValueError(f"{screen}.dc.html draws the camera buttons differently")
        views = buttons
        drawn = _mark(text, f"{screen}.dc.html")
        if mark is not None and drawn != mark:
            raise ValueError(f"{screen}.dc.html draws the Flexus mark differently")
        mark = drawn
    for screen in PANELS:
        text = (mockups / f"{screen}.dc.html").read_text(encoding="utf-8")
        for name, path in js_table(text, "icons", "this._icons = ").items():
            if icons.setdefault(name, path) != path:
                raise ValueError(f"{screen}.dc.html draws the icon {name} differently")
    for name, path in key_icons((mockups / "Search.dc.html").read_text(encoding="utf-8")).items():
        if icons.setdefault(name, path) != path:
            raise ValueError(f"the icon {name} is drawn differently by Search.dc.html")
    settings = (mockups / "Settings.dc.html").read_text(encoding="utf-8")
    if _mark(settings, "Settings.dc.html") != mark:
        raise ValueError("Settings.dc.html draws the Flexus mark differently")
    sections = _sections(settings)
    for screen, added in (("Agents.dc.html", "AI agents"),
                          ("AssistantSettings.dc.html", "Assistant")):
        sections = _added_sections(sections, (mockups / screen).read_text(encoding="utf-8"),
                                   screen, added)
    shades = section_icons(design, icons)
    return {"icons": icons, "views": views, "mark": mark, "sections": sections,
            "shades": shades}


def _path(path, indent, used):
    """Path data as Python source starting at column `used`: on one line if it fits, else as
    adjacent literals on lines of their own, each a run of whole subpaths (from one M on)."""
    one = json.dumps(path)
    if used + len(one) + 1 <= WIDTH:
        return one
    pad = " " * (indent + 4)
    pieces, cur = [], ""
    parts = []
    for sub in re.split(r"(?=M)", path):
        # A subpath too long for a line of its own, as the paperclip's, is cut at its commands.
        long = len(pad) + len(json.dumps(sub)) > WIDTH
        parts += re.split(r"(?=[a-zA-Z])", sub) if long else [sub]
    for part in parts:
        if cur and len(pad) + len(json.dumps(cur + part)) > WIDTH:
            pieces.append(cur)
            cur = ""
        cur += part
    pieces.append(cur)
    return "(\n" + "\n".join(pad + json.dumps(p) for p in pieces) + "\n" + " " * indent + ")"


def icons_text(found):
    lines = [ICON_HEADER, "ICONS = {"]
    for name, path in found["icons"].items():
        lines.append(f"    {json.dumps(name)}: {_path(path, 4, 6 + len(json.dumps(name)))},")
    lines += ["}", "",
              "#: The 3D view's camera buttons, by the view each gives: an icon, stroked, with",
              "#: one of its faces filled in, in the same colour, this opaque.",
              "VIEWS = {"]
    for view, (icon, face, opacity) in found["views"].items():
        lines.append(f"    {json.dumps(view)}: ({json.dumps(icon)}, {json.dumps(face)}, "
                     f"{opacity!r}),")
    lines += ["}", "",
              "#: The icons also filled faintly, in the same colour, this opaque: the solid",
              "#: shapes of the section calculator's list.",
              "SHADES = {"]
    for name, opacity in found["shades"].items():
        lines.append(f"    {json.dumps(name)}: {opacity!r},")
    mark = found["mark"]
    lines += ["}", "",
              "#: The Flexus mark, on a rounded square of the look's accent, its corners markR:",
              "#: the path stroked in onAccent, this wide, and a dot of onAccent at (x, y),",
              "#: this radius.",
              "MARK = {",
              f"    \"path\": {json.dumps(mark['path'])},",
              f"    \"stroke\": {mark['stroke']!r},",
              f"    \"dot\": {mark['dot']!r},",
              "}", "",
              "#: The Settings dialog's sections, in order: (name, icon, the part of the icon",
              "#: filled in).",
              "SETTINGS_SECTIONS = ("]
    for label, path, fill in found["sections"]:
        one = f"    ({json.dumps(label)}, {json.dumps(path)}, {json.dumps(fill)}),"
        if len(one) <= WIDTH:
            lines.append(one)
        else:
            lines += [f"    ({json.dumps(label)},", f"     {_path(path, 5, 5)},",
                      f"     {json.dumps(fill)}),"]
    lines.append(")")
    return "\n".join(lines) + "\n"


def main(argv):
    written = {TARGET: module_text(extract(), extract_settings()),
               ICON_TARGET: icons_text(extract_icons())}
    if "--check" in argv:
        stale = [target for target, text in written.items()
                 if (target.read_text(encoding="utf-8") if target.exists() else "") != text]
        for target in stale:
            print(f"{target} differs from the design: run {pathlib.Path(__file__).name}")
        if not stale:
            print("tokens.py and icons.py match the design")
        return 1 if stale else 0
    for target, text in written.items():
        target.write_text(text, encoding="utf-8", newline="\n")
        print("wrote", target)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
