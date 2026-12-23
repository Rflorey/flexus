# ruff: noqa
"""Turn panel.json (panel_measure.py) into tests/gui_qt/panel_mockup.py, the numbers, and the
reference crops in tests/gui_qt/results_reference/ (panel-<screen>-<look>-strip.png, -plot.png and
-status.png).

Usage: python -I panel_convert.py OUTDIR DEST   (DEST is tests/gui_qt)"""
import json
import pathlib
import pprint
import sys

from PIL import Image

OUT = pathlib.Path(sys.argv[1])
DEST = pathlib.Path(sys.argv[2])
data = json.load(open(OUT / "panel.json"))


def rnd(rect):
    return tuple(round(v, 2) for v in rect)


def tx(e):
    return (e["text"], *rnd(e["rect"]), e["size"], int(e["weight"]), e["family"])


def els(items, tag=None, aria=None):
    return [e for e in items if e["k"] == "el" and (tag is None or e["tag"] == tag)
            and (aria is None or e["aria"] == aria)]


def strip(m):
    items = m["strip"]
    tabs = []
    for i, e in enumerate(items):
        if e["k"] == "el" and e["tag"] == "button" and not e["aria"].startswith(("Export", "Maximise")) \
                or (e["k"] == "el" and e["tag"] == "button" and e["aria"].startswith("Problems")):
            text = next(t for t in items[i + 1:i + 4] if t["k"] == "tx")
            tabs.append({"name": text["text"], "rect": rnd(e["rect"]), "text": tx(text),
                         "color": e["color"]})
    badge = next(e for e in els(items, "span") if e["rect"][2] == 18 and e["rect"][3] == 18)
    badge_text = next(t for t in items if t["k"] == "tx" and t["text"] == "1")
    buttons = {e["aria"]: rnd(e["rect"]) for e in els(items, "button")
               if e["aria"] in ("Export plot", "Maximise panel")}
    icons = [rnd(e["rect"]) for e in els(items, "svg")]
    return {"rect": rnd(m["stripRect"]), "bg": items[0]["bg"], "bw": items[0]["bw"],
            "bc": items[0]["bc"], "tabs": tabs,
            "badge": {"rect": rnd(badge["rect"]), "bg": badge["bg"], "color": badge["color"],
                      "radius": badge["radius"], "text": tx(badge_text)},
            "buttons": buttons, "icons": icons}


def header(m):
    items = m["panel"]
    h3 = els(items, "h3")[0]
    hx, hy, hw, hh = h3["rect"]
    title = [tx(e) for e in items if e["k"] == "tx" and hx - 0.5 <= e["rect"][0]
             and e["rect"][0] + e["rect"][2] <= hx + hw + 0.5 and hy - 3 <= e["rect"][1]
             and e["rect"][1] + e["rect"][3] <= hy + hh + 3]
    spans = els(items, "span")
    subtitle = next(tx(t) for t in items if t["k"] == "tx" and t["text"].startswith(("x =", "node")))
    chips = [e for e in spans if e["rect"][3] == 22]
    out = []
    for chip in chips:
        x, y, w, h = chip["rect"]
        part = [e for e in items if e is not chip and x - 0.5 <= e["rect"][0]
                and e["rect"][0] + e["rect"][2] <= x + w + 0.5 and y - 0.5 <= e["rect"][1]
                and e["rect"][1] + e["rect"][3] <= y + h + 0.5]
        out.append({"rect": rnd(chip["rect"]), "bg": chip["bg"], "bc": chip["bc"],
                    "bw": chip["bw"], "radius": chip["radius"],
                    "glyph": [rnd(e["rect"]) for e in part if e["k"] == "el" and e["tag"] == "svg"],
                    "texts": [tx(e) for e in part if e["k"] == "tx"]})
    return {"rect": rnd(next(e for e in items[1:3] if e["k"] == "el")["rect"]),
            "h3": rnd(h3["rect"]), "title": title, "subtitle": subtitle, "chips": out}


def svg(m):
    scale = m["svgScale"]
    return {"rect": rnd(m["svgRect"]), "scale": [round(v, 4) for v in scale],
            "texts": [tx_svg(e) for e in m["svgParts"] if e["tag"] == "text"],
            "circles": [{"rect": rnd(e["rect"]), "fill": e["fill"], "stroke": e["stroke"],
                         "at": e["attrs"][:3]} for e in m["svgParts"] if e["tag"] == "circle"],
            "chip": next({"rect": rnd(e["rect"]), "fill": e["fill"]} for e in m["svgParts"]
                         if e["tag"] == "rect")}


def tx_svg(e):
    return (e["text"], *rnd(e["rect"]), e["size"], int(e["weight"]), e["family"], e["fill"],
            e["stroke"], tuple(e["attrs"][3:5]))


def status(m):
    items = m["status"]
    warn = next(e for e in els(items, "a"))
    icon = next(e for e in els(items, "svg") if e["rect"][0] == warn["rect"][0])
    text = next(t for t in items if t["k"] == "tx" and t["text"].startswith("Member"))
    return {"footer": rnd(m["statusRect"]), "rect": rnd(warn["rect"]), "icon": rnd(icon["rect"]),
            "icon_color": icon["color"], "text": tx(text), "text_color": warn["color"]}


result = {}
refs = DEST / "results_reference"
for key, m in data.items():
    screen, look = key.split("-")
    result[(screen, look)] = {"card": rnd(m["card"]), "strip": strip(m), "header": header(m),
                              "svg": svg(m), "status": status(m), "panel": rnd(m["panelRect"])}
    image = Image.open(OUT / "reference" / f"{screen.lower()}-{look}-panel.png").convert("RGB")
    cx, cy, cw, ch = m["card"]
    sx, sy, sw, sh = m["stripRect"]
    px, py, pw, ph = m["panelRect"]
    fx, fy, fw, fh = m["statusRect"]

    def snap(v):
        return int(v + 0.5)

    crops = {"strip": (cx + sx, cy + sy, sw, sh), "plot": (cx + px, cy + py, pw, ph),
             "status": (fx, fy, fw, fh)}
    for name, (x, y, w, h) in crops.items():
        if name == "plot" and screen != "Diagrams":  # Main's is a nonlinear plot: not built
            continue
        image.crop((snap(x), snap(y), snap(x + w), snap(y + h))).save(
            refs / f"{screen.lower()}-{look}-panel-{name}.png", optimize=True)
text = ('"""U6\'s parts of the mockups: the bottom panel\'s tab strip and Plot tab (Diagrams.dc.html\'s,\n'
        "the strip Main's too) and the status bar's warning item, as Chrome lays them out and\n"
        "paints them at 100 %, in each look, measured in headless Edge with the fonts the app bundles\n"
        "(panel_measure.py), and copied here as measured, so that nothing the app works out is\n"
        "checked against itself.\n\n"
        "Coordinates are px from the top left of the bottom card, border included, which is the\n"
        "stepper's card, the svg's from the svg's own; the status item's from the status bar's.\n"
        "Texts are (text, x, y, width, height, size, weight, family), the svg's with their fill, stroke\n"
        'and the x and y they are set at. results_reference/ has Edge\'s picture of each."""\n\n'
        "# ruff: noqa: E501 (the tables as measured)\n\n"
        "PANEL = " + pprint.pformat(result, width=110, sort_dicts=False, compact=True) + "\n")
(DEST / "panel_mockup.py").write_text(text, encoding="utf-8")
print(len(text))
