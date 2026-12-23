# ruff: noqa
"""Turn oracle.json (measure_u5.py) into tests/gui_qt/results_mockup.py and the reference
crops in tests/gui_qt/results_reference/."""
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


def els(items, tag=None, aria=None):
    return [e for e in items if e["k"] == "el" and (tag is None or e["tag"] == tag)
            and (aria is None or e["aria"] == aria)]


def legend(m):
    items = m["legend"][0]
    root = items[0]
    bar = next(e for e in items if e["k"] == "el" and e["bgi"].startswith("linear-gradient"))
    texts = [e for e in items if e["k"] == "tx"]
    ticks = [e for e in els(items, "span") if e["rect"][2] == 4 and e["rect"][3] == 1]
    return {"rect": rnd(root["rect"]), "bg": root["bg"], "bc": root["bc"], "bw": root["bw"],
            "radius": root["radius"], "texts": [tx(e) for e in texts],
            "bar": rnd(bar["rect"]), "bar_radius": bar["radius"],
            "bar_gradient": bar["bgi"], "ticks": [rnd(e["rect"]) for e in ticks],
            "tick_color": ticks[0]["bg"]}


def tools(m):
    items = m["tools"]
    root = items[0]
    buttons = {e["aria"]: rnd(e["rect"]) for e in els(items, "button")}
    icons = [rnd(e["rect"]) for e in els(items, "svg")]
    rule = next(e for e in els(items, "span"))
    return {"rect": rnd(root["rect"]), "bg": root["bg"], "bc": root["bc"], "radius": root["radius"],
            "buttons": buttons, "icon": icons[0], "rule": rnd(rule["rect"]), "rule_color": rule["bg"],
            "icon_color": els(items, "button")[0]["color"]}


def key_card(m):
    """The Diagrams mockup's diagram key: its box, texts, the swatches and the scale glyph, the
    rule between them, and the colours drawn."""
    items = m["legend"][0]
    root = items[0]
    texts = [tx(e) for e in items if e["k"] == "tx"]
    svgs = [rnd(e["rect"]) for e in els(items, "svg")]
    rects = [(rnd(e["rect"]), e["fill"], e["stroke"]) for e in els(items, "rect")]
    rule = next(e for e in els(items, "div") if e["rect"][3] == 1)
    return {"rect": rnd(root["rect"]), "bg": root["bg"], "bc": root["bc"], "bw": root["bw"],
            "radius": root["radius"], "texts": texts, "svgs": svgs, "swatches": rects,
            "rule": rnd(rule["rect"]), "rule_color": rule["bg"], "label": root["aria"]}


def peaks(m):
    """The Diagrams mockup's peak labels: each one's anchor, stem, dot and chip, from the
    view's top left inside its border, and the chip's texts and colours."""
    out = []
    for items in m["peaks"]:
        spans = [e for e in items if e["k"] == "el" and e["tag"] == "span"]  # (the anchor has no size)
        if len(spans) < 4:  # the selection's tag has no dot
            continue
        stem, dot, chip = spans[0], spans[1], spans[2]
        anchor = (dot["rect"][0] + dot["rect"][2] / 2, dot["rect"][1] + dot["rect"][3] / 2)
        out.append({"anchor": rnd(anchor), "stem": rnd(stem["rect"]),
                    "stem_color": stem["bg"], "dot": rnd(dot["rect"]), "dot_color": dot["bg"],
                    "dot_border": dot["bc"], "chip": rnd(chip["rect"]), "chip_bg": chip["bg"],
                    "chip_border": chip["bc"], "radius": chip["radius"],
                    "texts": [tx(e) for e in items if e["k"] == "tx"]})
    return out


def selection(m):
    """The Diagrams mockup's tag of the selected member (B7 · Bottom chord): its stem and chip, the
    chip's text and colours, and the member's middle the stem stands on, from the view's top left
    inside its border."""
    for items in m["peaks"]:
        spans = [e for e in items if e["k"] == "el" and e["tag"] == "span"]
        if len(spans) == 2:  # a stem and a chip: no dot
            stem, chip = spans
            text = next(e for e in items if e["k"] == "tx")
            sx, sy, sw, sh = stem["rect"]
            return {"anchor": rnd((sx + sw / 2, sy + sh)), "stem": rnd(stem["rect"]),
                    "stem_color": stem["bg"], "chip": rnd(chip["rect"]), "chip_bg": chip["bg"],
                    "chip_border": chip["bw"], "radius": chip["radius"], "text": tx(text),
                    "text_color": text["color"]}
    raise LookupError("the mockup has no selected member's tag")


def stepper(m):
    items = m["stepper"]
    row = items[1]
    group = next(e for e in els(items, "div") if e["role"] == "group" or "stepper" in e["aria"])
    buttons = {e["aria"]: (rnd(e["rect"]), e["bg"], e["color"], e["op"]) for e in els(items, "button")
               if e["aria"].split(" ")[0] in ("Previous", "Play", "Next")}
    icons = [rnd(e["rect"]) for e in els(items, "svg")][:3]
    spans = [e for e in els(items, "span")
             if e["rect"][1] < 40 and e["rect"][0] > 60 and e["rect"][0] < 640]
    bar = next(e for e in spans if e["rect"][3] == 4 and e["bg"] != "rgba(0, 0, 0, 0)"
               and e["bg"] != spans[0]["bg"] or e["rect"][3] == 4)
    bars = [e for e in spans if e["rect"][3] == 4]
    ticks = [rnd(e["rect"]) for e in spans if e["rect"][2] == 1 and e["rect"][3] == 5]
    thumb = next(e for e in spans if e["rect"][2] == 14 and e["rect"][3] == 14)
    words = []
    for e in items:
        if e["k"] == "tx" and e["rect"][1] < 40 and e["rect"][0] > 560:
            words.append(tx(e))
            if e["text"] in ("SLS-1", "λ = 0.90"):
                break
    return {"card": rnd(m["card"]), "row": rnd(row["rect"]), "row_border": row["bw"],
            "row_border_color": row["bc"], "buttons": buttons, "icons": icons,
            "track": rnd(bars[0]["rect"]), "track_color": bars[0]["bg"],
            "fill": rnd(bars[1]["rect"]) if len(bars) > 1 else None,
            "fill_color": bars[1]["bg"] if len(bars) > 1 else None,
            "ticks": ticks, "tick_color": next(e for e in spans if e["rect"][2] == 1)["bg"],
            "thumb": rnd(thumb["rect"]), "thumb_bg": thumb["bg"], "thumb_border": thumb["bc"],
            "words": words[:4]}


def ribbon(m):
    items = m["ribbon"]
    buttons, labels = [], []
    for i, e in enumerate(items):
        if e["k"] == "el" and e["tag"] == "button" and not e["aria"]:
            text = next(t for t in items[i + 1:i + 4] if t["k"] == "tx")
            buttons.append((text["text"], rnd(e["rect"]), e["bg"], int(text["weight"]), text["rect"][0:2]))
        if e["k"] == "tx" and e["size"] == "11px":
            labels.append(tx(e))
    rules = [rnd(e["rect"]) for e in els(items, "span") if e["rect"][2] == 1]
    return {"rect": rnd(m["ribbonBox"]), "buttons": buttons, "labels": labels, "rules": rules,
            "bg": items[0]["bg"], "radius": items[0]["radius"]}


def status(m):
    items = m["status"]
    zoom = next(e for e in els(items, "button") if e["aria"] == "Zoom 100%")
    text = next(e for e in items if e["k"] == "tx" and e["text"] == "100%")
    return {"rect": rnd(zoom["rect"]), "text": tx(text)}


def study(m):
    items = m["study"]
    root = items[0]
    selects = [(e["aria"], rnd(e["rect"]), e["bg"], e["bc"], e["radius"]) for e in els(items, "select")]
    icons = [(rnd(e["rect"]), e["color"]) for e in els(items, "svg")]
    texts = [(*tx(e), e["color"]) for e in items if e["k"] == "tx"]
    lines = [rnd(e["rect"]) for e in els(items, "div")[1:]]
    label = rnd(next(e for e in els(items, "label"))["rect"])
    return {"rect": rnd(root["rect"]), "bg": root["bg"], "bc": root["bc"], "bw": root["bw"],
            "radius": root["radius"], "lines": lines, "texts": texts, "selects": selects,
            "icons": icons, "label": label}


def cube(m):
    items = m["cube"]
    polygons = [(rnd(e["rect"]), e["fill"], e["stroke"]) for e in els(items, "polygon")]
    texts = [(tx(e), next(i for i in items if i["k"] == "el" and i["tag"] == "text"
                          and rnd(i["rect"])[0] <= rnd(e["rect"])[0] + 1)["fill"])
             for e in items if e["k"] == "tx"]
    return {"rect": rnd(m["cubeRect"]), "polygons": polygons,
            "texts": [(t, color) for t, color in texts]}


result = {}
refs = DEST / "results_reference"
refs.mkdir(parents=True, exist_ok=True)
for key, m in data.items():
    if key.count("-") != 1:  # a state of the study card, read with its look below
        continue
    screen, look = key.split("-")
    entry = {"viewport": rnd(m["viewport"]), "stepper": stepper(m), "ribbon": ribbon(m),
             "status": status(m)}
    if screen == "Diagrams":
        entry["key"] = key_card(m)
        entry["peaks"] = peaks(m)
        entry["selection"] = selection(m)
        entry["study"] = study(m)
    if screen == "Main":
        entry["legend"] = legend(m)
        entry["tools"] = tools(m)
        entry["cube"] = cube(m)
        entry["study"] = {kind: study(data[f"Main-{look}-{kind}"])
                          for kind in ("static", "modal", "buckling")}
    result[(screen, look)] = entry
    image = Image.open(OUT / "reference" / f"{screen.lower()}-{look}.png").convert("RGB")
    vx, vy, _, _, bw = m["viewport"]
    crops = {"ribbon": m["ribbonBox"],
             "card": [m["card"][0], m["card"][1], m["card"][2], 78]}
    if screen == "Diagrams":
        lr = m["legendRect"][0]
        crops["key"] = [vx + bw + lr[0], vy + bw + lr[1], lr[2], lr[3]]
        sx, sy, sw, sh = m["studyRect"]
        card = data[f"Diagrams-{look}-card"]  # the card with nothing over it
        assert card["studyRect"] == m["studyRect"] and card["study"] == m["study"]
        card_page = Image.open(OUT / "reference" / f"diagrams-{look}-card.png").convert("RGB")
        card_page.crop((int(vx + bw + sx + 0.5), int(vy + bw + sy + 0.5), int(vx + bw + sx + sw + 0.5),
                        int(vy + bw + sy + sh + 0.5))).save(
            refs / f"diagrams-{look}-study.png", optimize=True)
    if screen == "Main":
        lr = m["legendRect"][0]
        crops["legend"] = [vx + bw + lr[0], vy + bw + lr[1], lr[2], lr[3]]
        t = m["tools"][0]["rect"]
        crops["tools"] = [vx + bw + t[0] - 2, vy + bw + t[1] - 2, t[2] + 4, t[3] + 4]
    def snap(v):
        return int(v + 0.5)

    if screen == "Main":
        cx, cy, cw, ch = m["cubeRect"]
        crops["cube"] = [vx + bw + cx, vy + bw + cy, cw, ch]
        for kind in ("static", "modal", "buckling"):
            v = data[f"Main-{look}-{kind}"]
            sx, sy, sw, sh = v["studyRect"]
            variant = Image.open(OUT / "reference" / f"main-{look}-{kind}.png").convert("RGB")
            x, y = v["viewport"][0] + v["viewport"][4] + sx, v["viewport"][1] + v["viewport"][4] + sy
            variant.crop((snap(x), snap(y), snap(x + sw), snap(y + sh))).save(
                refs / f"main-{look}-study-{kind}.png", optimize=True)

    for name, (x, y, w, h) in crops.items():
        image.crop((snap(x), snap(y), snap(x + w), snap(y + h))).save(
            refs / f"{screen.lower()}-{look}-{name}.png", optimize=True)
text = ('"""The mockups\' parts that U5 builds, as Chrome lays them out and paints them at 100 %, in\n'
        "each look: the results ribbon (Main.dc.html's), the colour legend and the viewport's\n"
        "tools, the study card and the view cube over the 3D view (Main), and the stepper strip at the top of the bottom panel (Main's\n"
        "increment stepper and Diagrams' load-case stepper with its controls off), measured in\n"
        "headless Edge with the fonts the app bundles (results_measure.py), and copied here as\n"
        "measured, so that nothing the app works out is checked against itself.\n\n"
        "Coordinates are px: the legend's and the tools' from the 3D view's top left inside its\n"
        "border; the stepper's from its card's top left, border included; the ribbon's from the\n"
        "ribbon's own. Texts are (text, x, y, width, height, size, weight, family), x and y the\n"
        'top left of the line Chrome sets it in. results_reference/ has Edge\'s picture of each."""\n\n'
        "# ruff: noqa: E501 (the tables as measured)\n\n"
        "ORACLE = " + pprint.pformat(result, width=100, sort_dicts=False) + "\n")
(DEST / "results_mockup.py").write_text(text, encoding="utf-8")
print(len(text))
