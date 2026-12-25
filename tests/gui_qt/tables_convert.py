# ruff: noqa
"""Turn oracle.json (tables_measure.py) into tests/gui_qt/tables_mockup.py.

Usage: python -I tables_convert.py OUTDIR DESTDIR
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
    out = {"text": t["text"], "x": round(t["x"], 3), "base": round(t["base"], 3), "w": round(t["w"], 3),
           "size": t["size"], "weight": int(t["weight"]), "family": t["family"], "color": t["color"]}
    if t["spacing"] != "normal":
        out["spacing"] = t["spacing"]
    if t["transform"] != "none":
        out["transform"] = t["transform"]
    if t["caps"] != "normal":
        out["caps"] = t["caps"]
    return out


def bw(p):
    return p["bw"].split()[0]


def box(p):
    """A box's paint: background, border (width, colour), radius, shadow."""
    return {"bg": p["bg"], "border": (bw(p), p["bc"]), "radius": p["radius"], "shadow": p["shadow"], "pad": p["pad"]}


def ico(i):
    return None if i is None else {"rect": rect(i["rect"]), "color": i["color"]}


def ribbon(m):
    r = m["ribbon"]
    group = next(g for g in r["groups"] if g["aria"] == "Tables")
    button = next(b for b in r["buttons"] if b["group"] == "Tables")
    return {"box": rect(r["box"]), "group": rect(group["rect"]), "label": tx(group["label"]),
            "button": rect(button["rect"]), "texts": [tx(t) for t in button["texts"]],
            "icon": rect(button["icon"]), "icon_color": button["iconColor"], "chevron": rect(button["chevron"]),
            "title": button["title"], "groups": {g["aria"]: rect(g["rect"]) for g in r["groups"]}}


def strip(m):
    return {"panel": rect(m["panel"]["rect"]), "strip": rect(m["strip"]["rect"]), "pad": m["strip"]["paint"]["pad"],
            "count": {"rect": rect(m["count"]["rect"]), "texts": [tx(t) for t in m["count"]["texts"]]},
            "info": {"rect": rect(m["info"]["rect"]), "icon": ico(m["info"]["icon"]), "radius": m["info"]["paint"]["radius"],
                     "tip": m["info"]["tip"]},
            "filter": {"rect": rect(m["filter"]["rect"]), **box(m["filter"]["paint"]), "icon": ico(m["filter"]["icon"]),
                       "placeholder": tx(m["filter"]["placeholder"])},
            "buttons": [{"rect": rect(b["rect"]), **box(b["paint"]), "icon": ico(b["icon"]), "text": tx(b["texts"][0]),
                         "title": b["title"]} for b in m["buttons"]]}


def heads(m):
    return {"row": rect(m["headRow"]), "table": rect(m["table"]["rect"]), "grid": rect(m["table"]["grid"]),
            "heads": [{"rect": rect(h["rect"]), "align": h["align"], "pad": h["paint"]["pad"], "rule": h["paint"]["bcb"],
                       "texts": [tx(t) for t in h["texts"]], "calc": ico(h["calc"])} for h in m["heads"]]}


def rows(m):
    out = []
    for r in m["rows"]:
        if int(r["index"]) - 1 not in (5, 7, 12):  # a plain row, the selected one, the refused one
            continue
        cells = []
        for c in r["cells"]:
            e = {"rect": rect(c["rect"]), "bg": c["paint"]["bg"], "rule": c["paint"]["bcb"], "pad": c["paint"]["pad"],
                 "texts": [tx(t) for t in c["texts"]]}
            if "edit" in c:
                e["bg"] = None
            if "chevron" in c:
                e["chevron"] = ico(c["chevron"])
            if "tick" in c:
                e["tick"] = {"rect": rect(c["tick"]["rect"]), **box(c["tick"]["paint"])}
            if "edit" in c:
                e["edit"] = {"rect": rect(c["edit"]["rect"]), **box(c["edit"]["paint"]), "value": c["edit"]["value"],
                             "chevron": ico(c["edit"]["chevron"]), "weight": c["edit"]["paint"]["weight"],
                             "size": c["edit"]["paint"]["size"], "family": c["edit"]["paint"]["family"]}
            cells.append(e)
        out.append({"id": int(r["index"]) - 1, "selected": r["selected"] == "true", "rect": rect(r["rect"]), "cells": cells})
    return out


def rest(m):
    c = m["chip"]
    return {"chip": {"rect": rect(c["rect"]), **box(c["paint"]), "text": tx(c["texts"][0]), "icon": ico(c["icon"])},
            "foot": {"rect": rect(m["foot"]["rect"]), "icon": ico(m["foot"]["icon"]), "text": tx(m["foot"]["texts"][0])},
            "scroll": {"rect": rect(m["scroll"]["rect"]), "thumb": rect(m["scroll"]["thumb"]), "bg": m["scroll"]["paint"]["bg"]},
            "status": {"footer": rect(m["status"]["footer"]), "selected": rect(m["status"]["selected"]),
                       "item": rect(m["status"]["item"]),
                       "icon": ico(m["status"]["icon"]), "text": tx(m["status"]["texts"][0])},
            "browser": {"rect": rect(m["browser"]["rect"]), "bg": m["browser"]["paint"]["bg"], "radius": m["browser"]["paint"]["radius"],
                        "texts": [tx(t) for t in m["browser"]["texts"]], "icons": [ico(i) for i in m["browser"]["icons"]],
                        "title": m["browser"]["title"], "nav": rect(m["browser"]["nav"])}}


result = {n: {} for n in ("RIBBON", "STRIP", "HEADS", "ROWS", "REST")}
for look in LOOKS:
    m = data[look]
    result["RIBBON"][look] = ribbon(m)
    result["STRIP"][look] = strip(m)
    result["HEADS"][look] = heads(m)
    result["ROWS"][look] = rows(m)
    result["REST"][look] = rest(m)

DOC = '''"""The Tables mockup (docs/design/mockups/Tables.dc.html) as Chrome lays it out and paints it
at 100 % on its 1440 by 900 page, in each look: the Model ribbon's Tables button, the Members
table's strip, headings, three rows (member 5, 7 selected, member 12's End refused as "99"), the
danger chip, the last line, the status bar's table item and the Browser's highlighted Members
row. Measured in headless Edge with the fonts the app bundles (tables_measure.py), and copied
here as measured, so that nothing the app works out is checked against itself. Rects are
(x, y, width, height) to a 64th of a px, rounded to three places; a text's "base" is where its
baseline is (the line box's top plus the font's ascent: a glyph is painted on the pixel row below
round(base) halves up); colours are Chrome's computed rgb()/rgba() strings and a border is
(width, colour).

A text is {text, x, base, w (its advance), size, weight, family, color, spacing, transform,
caps}. An icon is {rect, color}.

RIBBON[look]: the Model ribbon (box, in the window; every other coordinate from the ribbon's
own top left): the Tables group's rect and label, its button (rect, texts: the name, icon,
icon_color, chevron), and the rects of all the ribbon's groups.
STRIP[look]: panel (the table's page, in the window), strip (from the page's top left, as
everything below is), pad, count (its rect and two texts: the number in mono, medium, and the
words), info (the (i) button: rect, icon, radius, tip), filter (rect, bg, border, radius, icon,
placeholder) and buttons (Add, Delete: rect, border, radius, icon, text).
HEADS[look]: row, table, grid (the grid and its scroll bar), and for each of the nine headings:
rect, align, pad, rule (the colour under it), texts (the name, in the label font, then the unit
in its own case), calc (the fx mark, for a worked-out column).
ROWS[look]: three of the nine rows shown, members 5 to 13: 5 (plain), 7 (selected) and 12 (its
End refused): id (the member's number), selected,
rect, and each cell: rect, bg, rule, pad, texts, chevron (a choice cell of the selected row),
tick (the tick box: rect, bg, border, radius), edit (the refused cell's input: rect, bg, border,
radius, shadow (the danger ring), value, chevron, size, family).
REST[look]: chip (the danger chip: rect, bg, radius, shadow, pad, text, icon), foot (the last
line: rect, icon, text), scroll (rect, thumb, bg), status (footer in the window; selected, item and icon
and text from the footer's top left: the selection's count, and the table's item), browser (the highlighted row, from the Browser's top
left: rect, bg, radius, texts, icons, title, nav (in the window)).
"""

# ruff: noqa: E501 (the tables as measured)

'''
text = DOC
for name in ("RIBBON", "STRIP", "HEADS", "ROWS", "REST"):
    text += f"{name} = " + pprint.pformat(result[name], width=110, sort_dicts=False) + "\n\n"
(DEST / "tables_mockup.py").write_text(text.rstrip("\n") + "\n", encoding="utf-8")
print(len(text))
