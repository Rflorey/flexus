"""The desktop app's four looks: Daylight, Drafting, Graphite and Midnight.

Every value comes from the mockups in docs/design, through tokens.py, which
docs/design/tools/design_tokens.py writes from them, so nothing here retypes one. This module
adds what the window, the 3D view and the plots need on top: the mockups' colours parsed,
translucent ones laid over what's behind them, contrast measured as WCAG 2 does, each look's
fonts in the order to ask for them, the font files that ship with Flexus and how far their
letters reach above and below a line's baseline, and the pictures of each look its card in
Settings ▸ Appearance shows. It also has the choices that dialog offers for the 3D view, its
colour scales and backgrounds, and the colours the 3D view draws with in a look with them
(view_colors). It uses no UI toolkit, so the Qt window, the 3D renderer and the tests can all
share it.

    >>> look = theme("graphite")
    >>> look.color("accent").hex, look.families("mono")
    ('#F59E0B', ('JetBrains Mono', 'Cascadia Mono', 'Consolas'))
"""
import json
import re
import struct
from dataclasses import dataclass
from functools import cache
from importlib import resources
from types import MappingProxyType

from .tokens import SETTINGS as _SETTINGS
from .tokens import THEMES as _TOKENS

NAMES = tuple(_TOKENS)
# Match Windows light and dark mode starts with these two, as the Settings dialog shows.
LIGHT = "daylight"
DARK = "graphite"
# The bundled families that have every character the app shows (tests/test_themes.py checks
# it). IBM Plex Mono and Space Grotesk aren't among them: they have no Greek, so no λ, σ or ρ.
COMPLETE = ("Inter", "IBM Plex Sans", "JetBrains Mono")

_HEX = r"#[0-9A-Fa-f]{8}\b|#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b"
_COLOR = re.compile(rf"{_HEX}|rgba?\([^)]*\)|\btransparent\b")
# CSS family names that pick a system font, not a named one.
_GENERIC = {"system-ui", "ui-sans-serif", "ui-monospace", "sans-serif", "serif", "monospace",
            "cursive", "fantasy", "emoji", "math", "fangsong"}
# What a look's list falls back to, for each kind of text, if none of its families is complete.
_FALLBACK = {"ui": "Inter", "head": "Inter", "mono": "JetBrains Mono"}


@dataclass(frozen=True)
class Color:
    """An sRGB colour: 0 to 255 a channel, and alpha from 0 (clear) to 1 (opaque)."""

    r: int
    g: int
    b: int
    a: float = 1.0

    @classmethod
    def parse(cls, text):
        """A CSS colour as the mockups write them: #RGB, #RRGGBB, #RRGGBBAA, rgb(), rgba()
        (alpha written as .8 or 0.8) or transparent."""
        s = text.strip()
        if s == "transparent":
            return cls(0, 0, 0, 0.0)
        if re.fullmatch(_HEX, s):
            h = s[1:]
            if len(h) == 3:
                h = "".join(c * 2 for c in h)
            a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
            return cls(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)
        m = re.fullmatch(r"rgba?\(\s*([^)]*)\)", s)
        if m:
            parts = [p.strip() for p in m.group(1).split(",")]
            if len(parts) in (3, 4) and all(re.fullmatch(r"\d+", p) for p in parts[:3]):
                r, g, b = (int(p) for p in parts[:3])
                a = float(parts[3]) if len(parts) == 4 else 1.0
                if max(r, g, b) <= 255 and 0 <= a <= 1:
                    return cls(r, g, b, a)
        raise ValueError(f"not a colour: {text!r}")

    @property
    def hex(self):
        """#RRGGBB, without the alpha."""
        return f"#{self.r:02X}{self.g:02X}{self.b:02X}"

    def over(self, base):
        """This colour laid over `base`, as a browser composites it (source over)."""
        a = self.a + base.a * (1 - self.a)
        if a == 0:
            return Color(0, 0, 0, 0.0)

        def mix(top, bottom):
            return round((top * self.a + bottom * base.a * (1 - self.a)) / a)
        return Color(mix(self.r, base.r), mix(self.g, base.g), mix(self.b, base.b), a)

    def luminance(self):
        """WCAG 2 relative luminance, of the colour as if opaque."""
        def channel(v):
            v /= 255
            return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * channel(self.r) + 0.7152 * channel(self.g) + 0.0722 * channel(self.b)

    def contrast(self, other):
        """WCAG 2 contrast ratio, 1 to 21, of two opaque colours."""
        hi, lo = sorted((self.luminance(), other.luminance()), reverse=True)
        return (hi + 0.05) / (lo + 0.05)


def colors_in(value):
    """Every colour a CSS value names, in order: a gradient's stops, a layer's colours."""
    return tuple(Color.parse(m) for m in _COLOR.findall(value)) if isinstance(value, str) else ()


@dataclass(frozen=True)
class Theme:
    """One look: its tokens under the mockups' names, with helpers to read them."""

    name: str
    label: str
    description: str
    window: MappingProxyType
    dialog: MappingProxyType
    scene: MappingProxyType
    #: The look in small, as its card in Settings ▸ Appearance draws it: its colours, and
    #: the gaps between its panels and their corners, in px.
    preview: MappingProxyType

    @property
    def scheme(self):
        """"light" or "dark"."""
        return self.window["scheme"]

    @property
    def dark(self):
        return self.scheme == "dark"

    def token(self, key):
        """A window token, or else one the Settings dialog adds."""
        if key in self.window:
            return self.window[key]
        if key in self.dialog:
            return self.dialog[key]
        raise KeyError(f"the {self.name} look has no token {key!r}")

    def color(self, key):
        """A token that is one colour."""
        return Color.parse(self.token(key))

    def backdrops(self, key):
        """The opaque colours a background token can show: each stop of a gradient, or for
        layers over a colour (Midnight's glows), each layer's colours over that colour.
        Empty for "none" or "transparent", which show what is behind them."""
        found = colors_in(self.token(key))
        opaque = [c for c in found if c.a == 1]
        if not opaque:
            return ()
        base = opaque[-1]
        return tuple(dict.fromkeys(c.over(base) for c in found))

    def families(self, role):
        """The font families to ask for, best first, for "ui", "mono" or "head" text: the
        look's own list without CSS's generic names, then, if none of those is a COMPLETE
        family, one that is, so every character has a bundled glyph."""
        stack = [f.strip().strip("'\"") for f in self.window[role].split(",")]
        names = [f for f in stack if f and f not in _GENERIC]
        if not set(names) & set(COMPLETE):
            names.append(_FALLBACK[role])
        return tuple(names)


@cache
def theme(name):
    """The look called `name`, one of NAMES."""
    if name not in _TOKENS:
        raise ValueError(f"no look {name!r}: the looks are {', '.join(NAMES)}")
    data = _TOKENS[name]
    return Theme(name, data["label"], data["description"], MappingProxyType(data["window"]),
                 MappingProxyType(data["dialog"]), MappingProxyType(data["scene"]),
                 MappingProxyType(data["preview"]))


def themes():
    """All four looks, in the order Settings lists them."""
    return tuple(theme(n) for n in NAMES)


def for_scheme(scheme, light=LIGHT, dark=DARK):
    """The look Match Windows shows when Windows is in `scheme` ("light" or "dark")."""
    if scheme not in ("light", "dark"):
        raise ValueError(f"scheme is 'light' or 'dark', not {scheme!r}")
    chosen = theme(light if scheme == "light" else dark)
    if chosen.scheme != scheme:
        raise ValueError(f"{chosen.label} is a {chosen.scheme} look, not a {scheme} one")
    return chosen


def fonts():
    """The bundled font files and their sources, from fonts/SOURCES.json: each entry has the
    file's name, family, weights (one, or a variable font's range), SHA-256, licence and
    the release it came from. Load the files with font_file(entry["file"])."""
    text = resources.files(__name__).joinpath("fonts", "SOURCES.json").read_text("utf-8")
    return tuple(json.loads(text)["fonts"])


def font_file(name):
    """A bundled font file, as an importlib.resources Traversable."""
    return resources.files(__name__).joinpath("fonts", name)


def preview_file(name):
    """The picture of the look ``name``'s 3D view that its card in Settings ▸ Appearance
    shows, a PNG, as an importlib.resources Traversable: the design's own, fixed, not the
    project's (D9; docs/design/tools/theme_previews.py makes them)."""
    return resources.files(__name__).joinpath("previews", f"{name}.png")


def _table(data, tag):
    """The table ``tag`` of a TrueType font, its file's bytes ``data``."""
    for at in range(12, 12 + 16 * struct.unpack(">H", data[4:6])[0], 16):
        if data[at:at + 4] == tag:
            offset, length = struct.unpack(">II", data[at + 8:at + 16])
            return data[offset:offset + length]
    raise ValueError(f"the font has no {tag.decode()} table")


@cache
def reach(family):
    """How far the bundled ``family``'s letters reach above its baseline and below it, from
    its font's hhea table, as a browser reads them: (above, below, the units of its size),
    in its own units. A browser rounds each, at a size, to whole px, which sets where text
    sits in its line (as size * above / units, exactly)."""
    entry = next((e for e in fonts() if e["family"] == family), None)
    if entry is None:
        raise ValueError(f"no bundled font is {family!r}")
    data = font_file(entry["file"]).read_bytes()
    units = struct.unpack(">H", _table(data, b"head")[18:20])[0]
    above, below = struct.unpack(">hh", _table(data, b"hhea")[4:8])
    return above, -below, units


# ---- Settings ▸ Appearance's choices for the 3D view ------------------------------------------

#: What Settings ▸ Appearance keeps for the 3D view's colour scale or background that is the
#: look's own: "Theme default".
THEME_DEFAULT = "theme"
#: The part of a matplotlib colour map that "Rainbow" draws, (map, low, high): jet, from pure
#: blue to red, as engineering programs colour results. No look has it as its own. (D6: the
#: other reading of the name is matplotlib's "rainbow", 0 to 1, purple to red.)
RAINBOW = ("jet", 0.11, 0.89)
#: The flat backgrounds, by the first word of their names in the list.
_FLAT = {"white": "#FFFFFF", "black": "#000000"}


def _scales():
    scales = {}
    for label in _SETTINGS["scales"]:
        name = label.lower()
        own = [tuple(look["scene"]["cmap"]) for look in _TOKENS.values()
               if look["scene"]["cmap"][0] == name]
        if not own and name != "rainbow":
            raise ValueError(f"no colour map for the colour scale {label!r}")
        scales[name] = (label, own[0] if own else RAINBOW)
    return MappingProxyType(scales)


#: The colour scales a result can be drawn in, besides the look's own, by the name kept for
#: each: its name in the list, and the part of a matplotlib colour map it is, (map, low,
#: high): the part the design draws the look whose own scale it is with, so Plasma is the
#: same in every look; Rainbow's is RAINBOW.
SCALES = _scales()
#: The backgrounds the 3D view can have, besides the look's own, by the name kept for each:
#: its name in the list and its colour.
BACKGROUNDS = MappingProxyType({label.split(",")[0].lower(): (label, _FLAT[label.split(",")[
    0].lower()]) for label in _SETTINGS["backgrounds"]})
#: The Background list's first item, the look's own.
BACKGROUND_DEFAULT = _SETTINGS["background_default"]


def scale_label(look):
    """The Result colour scale list's first item, for ``look``, a Theme: the look's own
    scale, named, "Theme default · Viridis"."""
    return _SETTINGS["scale_default"].format(look.dialog["cmapName"])


def view_colors(look, scale=THEME_DEFAULT, background=THEME_DEFAULT):
    """The colours the 3D view draws in, in ``look``, a Theme, by the names its renderer
    takes (render3d.DEFAULT_COLORS): the background at the bottom, and at the top, which
    it shades to, or None; the ink of nodes, labels, titles and the outline of what is
    selected; the look's accent, what is selected is drawn in, as the mockups draw it, and its
    warning colour, in which members whose design data is to look at are; the muted
    colour of the colour bar's numbers; the surface the members' labels stand on; and the
    colour scale results are drawn in, (map, low, high), the look's own by default (D5); the
    look's colours for a force diagram's positive and negative values; and its member colour,
    which members drawn as solids are, as the Solid mockup draws them.
    ``scale`` and ``background`` are as Settings ▸ Appearance keeps them: THEME_DEFAULT
    for the look's own, or a key of SCALES or of BACKGROUNDS. White and Black are flat,
    drawn on in the look's ink where it suits them, a light look's on white and a dark one's
    on black, and else in Daylight's or Graphite's (D7)."""
    if scale != THEME_DEFAULT and scale not in SCALES:
        raise ValueError(f"no colour scale {scale!r}")
    if background == THEME_DEFAULT:
        ink = look
        bottom, top = look.scene["bg"]
        surface = look.color("panel").hex
    elif background in BACKGROUNDS:
        dark = background == "black"
        ink = look if look.dark == dark else theme(DARK if dark else LIGHT)
        bottom, top = BACKGROUNDS[background][1], None
        surface = ink.color("panel").hex if dark else bottom
    else:
        raise ValueError(f"no background {background!r}")
    return {"background": bottom, "top": top, "ink": ink.scene["text"],
            "accent": look.color("accent").hex, "warning": look.color("warning").hex,
            "muted": ink.scene["muted"], "surface": surface,
            "scale": tuple(look.scene["cmap"]) if scale == THEME_DEFAULT else SCALES[scale][1],
            "diag_pos": look.color("diagPos").hex, "diag_neg": look.color("diagNeg").hex,
            "solid": look.color("member").hex}
