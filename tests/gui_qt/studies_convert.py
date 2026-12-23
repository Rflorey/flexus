# ruff: noqa
"""Turn oracle.json (studies_measure.py) into tests/gui_qt/studies_mockup.py and the reference
crops in tests/gui_qt/studies_reference/."""
import json
import pathlib
import pprint
import sys

from PIL import Image

OUT = pathlib.Path(sys.argv[1])
DEST = pathlib.Path(sys.argv[2])
data = json.load(open(OUT / "oracle.json"))


def rnd(rect):
    return tuple(round(v, 2) for v in rect)


def tx(e):
    return (e["text"], *rnd(e["rect"]), e["size"], int(e["weight"]), e["family"])


def ribbon(m):
    """The studies ribbon: its box and paint, every button (name, rect, bg, weight, text x and
    y, icon rect and colour, whether it has a chevron: a menu button), the 11px group labels, the
    groups and the 1px rules between them, all from the ribbon's top left."""
    items = m["ribbon"]
    root = items[0]
    buttons, labels = [], []
    starts = [i for i, e in enumerate(items) if e["k"] == "el" and e["tag"] == "button"]
    for n, i in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(items)
        for j in range(i + 1, end):  # a button's own parts end at the next group's label or rule
            e = items[j]
            if e["k"] == "el" and e["tag"] == "span" and e["rect"][2] == 1:
                end = j
                break
        parts = items[i + 1:end]
        e = items[i]
        text = next((t for t in parts if t["k"] == "tx"), None)
        svgs = [t for t in parts if t["k"] == "el" and t["tag"] == "svg"]
        if text is None or text["text"] in ("Study", "Time", "Run", "Output") and text["rect"][1] >= 36:  # the ribbon's own Collapse button
            name, weight, pos = e["aria"], 0, ()
        else:
            name, weight, pos = text["text"], int(text["weight"]), tuple(text["rect"][0:2])
        buttons.append((name, rnd(e["rect"]), e["bg"], weight, pos,
                        rnd(svgs[0]["rect"]), svgs[0]["color"], len(svgs) > 1))
    for e in items:
        # A group's name, under its buttons (whose own names are on a line above): its size
        # is the look's label size, 11px in Daylight and 12.5px in Drafting.
        if e["k"] == "tx" and e["text"] in ("Study", "Time", "Run", "Output") and e["rect"][1] >= 36:
            labels.append(tx(e))
    rules = [rnd(e["rect"]) for e in items if e["k"] == "el" and e["tag"] == "span" and e["rect"][2] == 1]
    bw = tuple(float(v.rstrip("px")) for v in root["bw"].split())
    return {"rect": rnd(m["ribbonBox"]), "bg": root["bg"], "radius": root["radius"],
            "bw": bw, "bc": root["bc"], "buttons": buttons, "labels": labels,
            "groups": [(g["aria"], rnd(g["rect"])) for g in m["groups"]], "rules": rules}


def snap(v):
    return int(v + 0.5)


result = {}
refs = DEST / "studies_reference"
refs.mkdir(parents=True, exist_ok=True)
for key, m in data.items():
    screen, look = key.split("-")
    result[look] = {"ribbon": ribbon(m)}
    image = Image.open(OUT / "reference" / f"{screen.lower()}-{look}.png").convert("RGB")
    x, y, w, h = m["ribbonBox"]
    image.crop((snap(x), snap(y), snap(x + w), snap(y + h))).save(
        refs / f"{screen.lower()}-{look}-ribbon.png", optimize=True)
text = ('"""The Dynamics mockup\'s studies ribbon (Dynamics.dc.html), as Chrome lays it out and\n'
        "paints it at 100 %, in each look: the ribbon's box, its groups (Study, Time, Run, Output)\n"
        "with their labels, the rules between them, and every button with its text and icon,\n"
        "measured in headless Edge with the fonts the app bundles (studies_measure.py), and copied\n"
        "here as measured, so that nothing the app works out is checked against itself.\n\n"
        "Coordinates are px from the ribbon's own top left. ORACLE[look][\"ribbon\"] has rect, bg,\n"
        "radius, bw (the four border widths), bc, buttons as (name, rect, bg, font weight, text\n"
        "(x, y), icon rect, icon colour, has a chevron), labels as (text, x, y, width, height, size,\n"
        "weight, family), groups as (aria-label, rect) and rules (the 1px separators' rects).\n"
        "studies_reference/ has Edge's picture of each."
        '"""\n\n'
        "# ruff: noqa: E501 (the tables as measured)\n\n"
        "ORACLE = " + pprint.pformat(result, width=100, sort_dicts=False) + "\n")
(DEST / "studies_mockup.py").write_text(text, encoding="utf-8")
print(len(text))
