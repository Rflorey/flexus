"""Write src/flexus/gui/themes/tokens.py from the mockups, so the app never retypes a value.

The four looks come from three places in docs/design:

- the screens' theme table: themes() in mockups/Main.dc.html. Dynamics.dc.html and
  Multibody.dc.html carry the same table, and this script stops if they don't;
- the Settings dialog's own surfaces and the looks' names: themes() and minis() in
  mockups/Settings.dc.html. The tokens it shares with the screens must match them;
- the 3D view: THEMES in tools/flexus_renders.py, the script that drew the mockups' 3D
  pictures.

Usage, from the repository: python docs/design/tools/design_tokens.py [--check]
--check writes nothing and fails if tokens.py differs from what the design gives.
"""
import ast
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
DESIGN = HERE.parent
TARGET = DESIGN.parent.parent / "src" / "flexus" / "gui" / "themes" / "tokens.py"
LOOKS = ("daylight", "drafting", "graphite", "midnight")
WIDTH = 100

HEADER = '''"""The four looks of the desktop app, as the mockups in docs/design define them.

Written by docs/design/tools/design_tokens.py: don't edit it by hand. Change the design, run
the script, and commit both. tests/test_themes.py fails if the two disagree.

Each look has
- "window": the screens' tokens, under the mockups' own names (colours, fonts, sizes in px);
- "dialog": what the Settings dialog adds, with the look's name and description;
- "scene": how the 3D view draws (background, colour scale, ghost, loads, axes, outlines).
"""

'''


# ---------------------------------------------------------------- the mockups' JavaScript

_TOKEN = re.compile(r"""\s*(?:(?P<str>'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")"""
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
    settings_src = (mockups / "Settings.dc.html").read_text(encoding="utf-8")
    settings = js_table(settings_src, "themes", "this._themes = ")
    minis = js_table(settings_src, "minis", "return ")
    scene = render_table((design / "tools" / "flexus_renders.py").read_text(encoding="utf-8"))
    for table in (screens["Main"], settings, minis, scene):
        if tuple(table) != LOOKS:
            raise ValueError(f"the design files don't list the looks {LOOKS} in that order")
    looks = {}
    for name in LOOKS:
        window, dialog = screens["Main"][name], settings[name]
        for key in SHARED_WITH_SETTINGS:
            if dialog[key] != window[key]:
                raise ValueError(f"Settings.dc.html's {name}.{key} is {dialog[key]!r}, "
                                 f"the screens' is {window[key]!r}")
        looks[name] = {
            "label": minis[name]["name"],
            "description": minis[name]["desc"],
            "window": window,
            "dialog": {k: v for k, v in dialog.items() if k not in window},
            "scene": scene[name],
        }
    return looks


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


def module_text(looks):
    return HEADER + "THEMES = " + _literal(looks, 0) + "\n"


def main(argv):
    text = module_text(extract())
    if "--check" in argv:
        current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if current != text:
            print(f"{TARGET} differs from the design: run {pathlib.Path(__file__).name}")
            return 1
        print("tokens.py matches the design")
        return 0
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print("wrote", TARGET)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
