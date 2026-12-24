# ruff: noqa
"""Turn oracle.json (units_measure.py) into tests/gui_qt/units_mockup.py.

Usage: python -I units_convert.py OUTDIR DESTDIR
"""
import json
import math
import pathlib
import pprint
import sys

OUT = pathlib.Path(sys.argv[1])
DEST = pathlib.Path(sys.argv[2])
data = json.load(open(OUT / "oracle.json"))
LOOKS = ("daylight", "drafting", "graphite", "midnight")


def snap(v):
    return int(math.floor(v + 0.5))


def painted(r):
    x, y, w, h = r
    left, top, right, bottom = snap(x), snap(y), snap(x + w), snap(y + h)
    return (left, top, right - left, bottom - top)


def tup(r):
    return tuple(round(v, 3) for v in r)


def boxes(m):
    return {k: (tup(r), painted(r)) for k, r in m["boxes"].items()}


def baselines(m):
    return {k: (round(t["x"], 3), round(t["base"], 3), snap(t["base"])) for k, t in m["texts"].items()}


def advances(m):
    out = {}
    for t in m["texts"].values():
        key = t["text"]
        w = round(t["w"], 3)
        if key in out and out[key] != w:
            key = f"{t['text']}@{t['size']}"
        out[key] = w
    return out


def bw(p):
    return p["bw"].split()[0]


def colours(m):
    p = m["paints"]
    c = {}
    cards = [i for i in range(4) if p.get(f"card.{i}.checked") == "true"]
    plain = [i for i in range(4) if p.get(f"card.{i}.checked") != "true"]
    if cards:
        c["ring.checked"] = p[f"card.{cards[0]}"]["shadow"]
        c["dot.checked"] = (bw(p[f"card.{cards[0]}.radio"]), p[f"card.{cards[0]}.radio"]["bc"])
    if plain:
        c["ring.unchecked"] = p[f"card.{plain[0]}"]["shadow"]
        c["dot.unchecked"] = (bw(p[f"card.{plain[0]}.radio"]), p[f"card.{plain[0]}.radio"]["bc"])
    c["card.bg"] = p["card.0"]["bg"]
    c["card.radius"] = p["card.0"]["radius"]
    s = p["select.len"]
    c["select.bg"], c["select.text"], c["select.radius"] = s["bg"], s["color"], s["radius"]
    c["select.len.border"] = (bw(s), s["bc"])
    c["select.sec.border"] = (bw(p["select.sec"]), p["select.sec"]["bc"])
    c["chevron"] = p["chevron.len"]["color"]
    c["item.bg"] = p["item.current"]["bg"]
    c["item.other.bg"] = p["item"]["bg"]
    c["item.text"] = p["item.current"]["color"]
    c["item.weight"] = (p["item"]["weight"], p["item.current"]["weight"])
    c["item.icon"] = p["item.icon"]["color"]
    c["item.icon.current"] = p["item.current.icon"]["color"]
    c["item.radius"] = p["item"]["radius"]
    for k in ("use", "reset", "ok", "cancel"):
        q = p[k]
        c[k] = {"bg": q["bg"], "border": (bw(q), q["bc"]), "color": q["color"], "weight": q["weight"],
                "radius": q["radius"], "opacity": q["op"]}
    if "use.check" in p:
        c["use.check"] = p["use.check"]["color"]
    c["rule"] = p["rule"]["bc"]
    c["info.icon"] = p["info"]["color"]
    c["dialog"] = {"bg": p["dialog"]["bg"], "bgi": p["dialog"]["bgi"], "text": p["dialog"]["color"], "border": (bw(p["dialog"]), p["dialog"]["bc"])}
    c["header.bg"] = p["header"]["bg"]
    c["nav.bg"] = p["nav"]["bg"]
    c["nav.border"] = p["nav"]["bcr"]
    c["footer"] = {"bg": p["footer"]["bg"], "border": p["footer"]["bc"]}
    c["heading"] = p["heading"]["color"]
    c["muted"] = p["intro"]["color"]
    c["caption"] = p["system"]["color"]
    if "also" in p:
        c["also"] = p["also"]["color"]
    if "chip" in p:
        c["chip"] = {"bg": p["chip"]["bg"], "color": p["chip"]["color"], "radius": p["chip"]["radius"], "weight": p["chip"]["weight"],
                     "dot": p["chip.dot"]["bg"], "based": p["based"]["color"]}
    return c


def parts(m):
    return {"BOXES": boxes(m), "BASELINES": baselines(m), "ADVANCES": advances(m), "COLOURS": colours(m)}


def diff(a, b):
    """What b has that a has not or has otherwise."""
    return {k: v for k, v in b.items() if a.get(k) != v}


result = {n: {} for n in ("BOXES", "BASELINES", "ADVANCES", "COLOURS", "CUSTOM", "APPLIED")}
for look in LOOKS:
    base = parts(data[f"default-{look}"])
    for n in ("BOXES", "BASELINES", "ADVANCES", "COLOURS"):
        result[n][look] = base[n]
    for state, name in (("custom", "CUSTOM"), ("applied", "APPLIED")):
        other = parts(data[f"{state}-{look}"])
        result[name][look] = {n: diff(base[n], other[n]) for n in ("BOXES", "BASELINES", "ADVANCES", "COLOURS")}

DOC = '''"""The Settings mockup's Units page (docs/design/mockups/Units.dc.html) as Chrome lays it out
and paints it at 100 %, in each look, in its default state (SI · kN, m picked, "Also in the
status bar" shown): the tests' oracle for where the page's parts are, measured in headless
Edge with the fonts the app bundles (units_measure.py), and copied here as they were measured,
so that nothing the app works out is checked against itself.

Coordinates are px in the dialog's client area (the 960 by 640 mockup less its 40 px header
and its 1 px border, as in settings_mockup.py): the nav is 208 wide at x 0, the content column
runs from x 236 to x 930, the footer is at y 542.

BOXES: by part and look, (exact, painted): Chrome's layout, to a 64th of a px, rounded to three
places, and each edge as Chrome paints it, rounded halves up: (x, y, width, height). Keys:
  nav, item (the nav's first item, General; the app's own one is "item.current"), item.current
  (Units, the highlighted one), item.icon, item.current.icon (their 18 px icons), dialog (the
  whole 960 by 640 dialog, so at (-1, -41)), main (the content area, scrolling), footer, reset,
  ok, cancel (the footer's buttons).
  heading, intro, system (the "Unit system" caption), also ("Also in the status bar").
  cards (the 4 cards' grid), card.N (N 0..3, in the order SI · kN, m / SI · N, mm /
  US · kip, ft / US · kip, in), card.N.radio (its 14 px radio circle; the card's ring is a
  box-shadow, not layout, so it is not a box: see COLOURS), card.N.row (the 18 px name row),
  card.N.default (the "Default" tag, card 0 only), card.N.samples and card.N.s1..s4 (the four
  sample lines, 11.5 px mono).
  quantities (its caption), qgrid (the 2 by 6 grid of rows); for each quantity key in len, sec,
  area, inertia, disp, rot, force, moment, line, stress, modulus, density (column by column):
  row.<key> (the whole label, 333 wide), label.<key> (the text's cell, flex 1), select.<key>
  (148 wide) and chevron.<key> (its 14 px arrow, inside the select's right end).
  rule (the divider: 1 px tall, the top border of the info row), info.row (the whole info row,
  rule included), info (the 18 px info icon), title ("These are the units for new projects."),
  note ("The open project, Footbridge 36 m, uses SI · kN, m."), use (the "Use for this project"
  button).
BASELINES: where each text starts on its baseline, (x, exact, painted). Keys: nav (General) and
nav.current (Units), heading, intro, system, also, card.N.name, card.N.default, card.N.s1..s4,
quantities, label.<key> and value.<key> (the select's shown value, on the label's baseline),
title, note, use, reset, ok, cancel.
ADVANCES: how wide Chrome draws each text, by its string (a string drawn at two sizes carries
"@size"): the ones that place something are "Also in the status bar", "Default", "Use for this
project", "Reset to defaults", "OK", "Cancel" and the card names and values.
COLOURS: by look, the CSS colours Chrome computed (rgb()/rgba() strings; a border is
(width, colour)): ring.checked and ring.unchecked (the cards' box-shadow rings, "0 0 0 2px accent"
and "0 0 0 1px border"), dot.checked and dot.unchecked (the radio circles' border), card.bg,
card.radius, select.bg / text / radius, select.len.border and select.sec.border, chevron,
item.bg (the highlighted nav item) and item.other.bg, item.text, item.weight (other, current),
item.icon and item.icon.current, item.radius, use / reset / ok / cancel (bg, border, color,
weight, radius, opacity), use.check (when shown: APPLIED), rule, info.icon, dialog (bg, bgi, text,
border: the midnight look's background is a gradient, in bgi), header.bg, nav.bg, nav.border,
footer (bg, border), heading, muted (the text's secondary colour), caption, also,
chip (CUSTOM only).
CUSTOM[look]: the same four tables, only what differs from the default or is new, with the
page in its Custom state (lengths in ft on a set based on SI · kN, m: nothing is picked, "Custom"
and "based on SI · kN, m" replace "Also in the status bar"): BOXES chip (the pill), chip.dot,
chip.row (the caption row), based; BASELINES chip.text and based; ADVANCES "Custom" and
"based on SI · kN, m"; COLOURS chip (bg, color, radius, weight, dot, based), select.len.border
(the changed row, in the accent); no card has a ring.checked then, and ring.unchecked is the same.
APPLIED[look]: the same, with "Use for this project" pressed (the label turns into "Used for this
project", 0.75 opacity, a check icon before it): BOXES use, use.check, title, note and
whatever else moved; BASELINES; ADVANCES; COLOURS use (opacity) and use.check.
"""

# ruff: noqa: E501 (the tables as measured)

'''
text = DOC
for name in ("BOXES", "BASELINES", "ADVANCES", "COLOURS", "CUSTOM", "APPLIED"):
    text += f"{name} = " + pprint.pformat(result[name], width=110, sort_dicts=False) + "\n\n"
(DEST / "units_mockup.py").write_text(text.rstrip("\n") + "\n", encoding="utf-8")
print(len(text))
