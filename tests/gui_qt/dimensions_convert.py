# ruff: noqa
"""Turn oracle.json (dimensions_measure.py) into tests/gui_qt/dimensions_mockup.py.

Usage: python -I dimensions_convert.py OUTDIR DESTDIR
"""
import json
import pathlib
import pprint
import sys

OUT = pathlib.Path(sys.argv[1])
DEST = pathlib.Path(sys.argv[2])
data = json.load(open(OUT / "oracle.json"))
LOOKS = ("daylight", "drafting", "graphite", "midnight")


def rect(r):
    return tuple(round(v, 3) for v in r)


def tx(t):
    if t is None:
        return None
    return {"text": t["text"], "x": round(t["x"], 3), "base": round(t["base"], 3), "w": round(t["w"], 3),
            "size": t["size"], "weight": int(t["weight"]), "family": t["family"], "color": t["color"]}


def bw(p):
    return p["bw"].split()[0]


def ribbon(m):
    r = m["ribbon"]
    p = r["paint"]
    groups = {}
    for g in r["groups"]:
        lab = tx(g["label"])
        lab.update(spacing=g["label"]["spacing"], transform=g["label"]["transform"], caps=g["label"]["caps"])
        groups[g["aria"]] = {"rect": rect(g["rect"]), "label": lab, "label_rect": rect(g["labelRect"])}
    buttons = {}
    for b in r["buttons"]:
        pr = {"true": True, "false": False, None: None}[b["pressed"]]
        buttons[f"{b['group']}/{b['label']['text']}"] = {
            "pressed": pr, "rect": rect(b["rect"]), "bg": b["paint"]["bg"], "color": b["paint"]["color"],
            "radius": b["paint"]["radius"], "text": tx(b["label"]), "icon": rect(b["icon"]), "icon_color": b["iconPaint"]["color"]}
    return {"box": rect(r["box"]), "bg": p["bg"], "border": (bw(p), p["bc"]), "radius": p["radius"],
            "groups": groups, "buttons": buttons,
            "rules": [(rect(x["rect"]), x["paint"]["bg"]) for x in r["rules"]],
            "collapse": {"rect": rect(r["collapse"]["rect"]), "icon": rect(r["collapse"]["icon"])}}


def status(m):
    s = m["status"]
    p = s["buttonPaint"]
    return {"footer": rect(s["footer"]), "footer_bg": s["footerPaint"]["bg"], "button": rect(s["button"]),
            "button_in_footer": rect(s["buttonInFooter"]), "bg": p["bg"], "radius": p["radius"], "pad": p["pad"],
            "text": tx(s["label"]), "icon": rect(s["icon"]), "icon_color": s["iconPaint"]["color"], "aria": s["aria"]}


def menu(m):
    mn = m["menu"]
    p = mn["paint"]
    rows = []
    for r in mn["rows"]:
        e = {"role": r["role"], "rect": rect(r["rect"]), "bg": r["paint"]["bg"], "radius": r["paint"]["radius"]}
        if r["role"] == "separator":
            rows.append(e)
            continue
        e["checked"] = {"true": True, "false": False, None: None}[r["checked"]]
        e["label"] = tx(r["label"])
        e["pad"] = r["paint"]["pad"]
        if "check" in r:
            e["check"] = rect(r["check"])
            e["check_color"] = r["checkPaint"]["color"]
        else:
            e["blank"] = rect(r["blank"])
        if "short" in r:
            e["short"] = tx(r["short"])
            e["short_rect"] = rect(r["shortRect"])
        rows.append(e)
    return {"rect": rect(mn["rect"]), "window": rect(mn["window"]), "bg": p["bg"], "border": (bw(p), p["bc"]),
            "radius": p["radius"], "shadow": p["shadow"], "pad": p["pad"], "rows": rows}


def scale(m):
    s = m["scale"]
    bp = s["barPaint"]
    return {"aria": s["aria"], "rect": rect(s["rect"]), "bar": rect(s["bar"]), "bar_border": (bw(bp), bp["bc"]),
            "segments": [(rect(x["rect"]), x["bg"]) for x in s["segments"]],
            "zero": {"rect": rect(s["zero"]["rect"]), "text": tx(s["zero"]["text"])},
            "end": {"rect": rect(s["end"]["rect"]), "text": tx(s["end"]["text"])},
            "viewport": rect(m["viewport"]["rect"]), "picture": rect(m["picture"]["rect"])}


def chips(m):
    out = []
    for c in m["chips"]:
        p = c["paint"]
        out.append({"text": c["text"], "left": c["left"], "top": c["top"], "transform": c["transform"],
                    "anchor": rect(c["anchor"]), "rect": rect(c["rect"]), "bg": p["bg"], "border": (bw(p), p["bc"]),
                    "radius": p["radius"], "pad": p["pad"], "text_at": tx(c["label"])})
    return out


result = {n: {} for n in ("RIBBON", "STATUS", "MENU", "SCALE", "CHIPS")}
for look in LOOKS:
    m = data[look]
    result["RIBBON"][look] = ribbon(m)
    result["STATUS"][look] = status(m)
    result["MENU"][look] = menu(m)
    result["SCALE"][look] = scale(m)
    result["CHIPS"][look] = chips(m)

DOC = '''"""The new parts of the Dimensions mockup (docs/design/mockups/Dimensions.dc.html) as Chrome
lays them out and paints them at 100 % on its 1440 by 900 page, in each look: the View ribbon
with its new Show group, the status bar's units button with its menu open, the scale bar and
the dimension chips. Measured in headless Edge with the fonts the app bundles
(dimensions_measure.py), and copied here as measured, so that nothing the app works out is
checked against itself. Rects are (x, y, width, height) to a 64th of a px, rounded to three
places; a text's "base" is where its baseline is (the line box's top plus the font's ascent: a
glyph is painted on the pixel row below round(base) halves up); colours are Chrome's computed
rgb()/rgba() strings and a border is (width, colour).

A text is {text, x, base, w (its advance), size, weight, family, color}.

RIBBON[look]: the View ribbon (role toolbar, "View ribbon"): box (in the window), bg, border,
radius; every other coordinate is from the ribbon's own top left.
  groups: by aria-label (Camera, Show, Panels, Theme): rect (the group's box: its x is the
    layout of the ribbon, so "Show"'s and "Panels"'s x tell what the new group does to it), label
    (the group's name text, plus spacing, transform, caps), label_rect.
  buttons: by "Group/label" (Camera/Fit, Camera/Iso, ..., Show/Dimensions, Show/Scale bar,
    Panels/Browser ..., Theme/Daylight ...): pressed (aria-pressed: True, False or None for a plain
    button), rect, bg (accentSoft when pressed, transparent otherwise: Camera/Iso is the unpressed
    model), color, radius, text (the label), icon (the 20 px icon's rect) and icon_color (accent
    when pressed, muted otherwise).
  rules: [(rect, bg)] the 1 px separators between groups, collapse: the Collapse button's rect
    and icon.
STATUS[look]: the status bar: footer rect and footer_bg (in the window), button (the units
button's rect in the window; pressed with its menu open: bg accentSoft), button_in_footer, bg,
radius, pad, text (the "m · kN · s" label, from the button's top left), icon (rect from the
button's top left), icon_color, aria.
MENU[look]: the open Units menu (role menu): rect (from the button's top left: it hangs above
it, so y is negative), window (the same in the window), bg, border, radius, shadow, pad, and rows in
order (the 4 systems, the separator, "Units settings…"). Each row's rect and text are from the
menu's own top left (its border-box). A row is {role, rect, bg (accentSoft for the checked
one), radius}; a menuitemradio or menuitem also has checked, label (text: x, base, size, weight),
pad, check (the 16 px check icon's rect) and check_color for the checked row, or blank (the same
16 px box, empty) for the others; the first four also have short (the "m · kN · s" text at the right
end: x, base, w) and short_rect. A separator is only {role, rect, bg}.
SCALE[look]: the scale bar, and its place, from the 3D viewport's bottom left (the border box, y
negative upwards): aria ("Scale bar: 5 m"), rect (the 24 px tall container), bar (the 7 px
bordered strip), bar_border, segments (five [(rect, bg)]: filled, empty, filled, empty,
filled), zero and end ({rect, text}: the "0" and "5 m" labels, centred on the bar's ends, 11 px
mono; "5 m" is 600 weight in the text colour, "0" muted), viewport (the 3D viewport's rect in
the window), picture (the picture box's rect from the viewport's top left; it is taller than
the viewport, which clips it).
CHIPS[look]: the three dimension chips in order (36.00 m, 3.00 m, 3.00 m), each {text, left,
top (the CSS %), transform, anchor (the point at left/top of the picture, from the picture's
top left), rect (from that anchor), bg, border, radius, pad, text_at (x, base from the anchor)}.
The first two are translate(-50%, -50%) (centred on the anchor); the third is translate(calc(-100% - 6px),
-50%): its right edge is 6 px left of its anchor, centred vertically.
"""

# ruff: noqa: E501 (the tables as measured)

'''
text = DOC
for name in ("RIBBON", "STATUS", "MENU", "SCALE", "CHIPS"):
    text += f"{name} = " + pprint.pformat(result[name], width=110, sort_dicts=False) + "\n\n"
(DEST / "dimensions_mockup.py").write_text(text.rstrip("\n") + "\n", encoding="utf-8")
print(len(text))
