# ruff: noqa
"""Measure what the LoadCases and Combinations boards (docs/design/mockups) have of the Loads tab, in
headless Edge with the app's bundled fonts, per look at 100 %: the ribbon's Loads page, the Browser's load
cases and combinations, Properties of a load case and of a combination, and the Member loads and
Combinations tables. For each text its box, baseline and font, and where its ink starts and ends in Edge's
picture, as envelope_measure.py does, whose parts this uses.

Usage: python -I loads_tab_measure.py OUTDIR FONTDIR DEST   (needs node and Edge; never run by the tests).
Writes DEST (tests/gui_qt/loads_tab_mockup.py). All paths absolute. OUTDIR gets the pages, the pictures and
Edge's profile: keep it out of the repository, and give no other run the same one.
"""
import pathlib
import pprint
import re
import subprocess
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from envelope_measure import CANVAS, LOOKS, RESOLVE, SCRIPT, Part, box, face_css, inside, run  # noqa: E402

BOARDS = "LoadCases", "Combinations"
FINDS = r"""
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const all = (root, s) => [...root.querySelectorAll(s)];
  const ribbon = document.querySelector('[aria-label="Loads ribbon"]'), aside = document.querySelector('aside');
  const nav = document.querySelector('nav[aria-label="Browser"]'), tab = document.querySelector('[role="tabpanel"]');
  const res = {ribbon: measure(ribbon), groups: all(ribbon, '[role=group]').map(e => measure(e)),
               tips: all(ribbon, '[role=group] button').map(e => e.title), nav: inside(nav),
               rows: all(nav, 'li > button').map(e => ({current: e.getAttribute('aria-current') === 'true', items: measure(e)})),
               aside: inside(aside), sections: all(aside, 'section').map(e => measure(e)), head: measure(aside.children[1]),
               strip: measure(tab.children[0]), table: all(tab, 'tr').map(e => [...e.children].map(c => measure(c))),
               foot: measure(tab.children[2])};
  const pre = document.createElement('pre'); pre.id = 'oracle'; pre.textContent = JSON.stringify(res);
  document.body.appendChild(pre);
}));
</script>
"""


def page(board, look, work):
    out = work / board
    subprocess.run(["node", str(RESOLVE), str(CANVAS / f"{board}.dc.html"), str(out)], capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    assert "<<MISSING" not in body, look
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>").replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    body = re.sub(r'<img src="[^"]*"', '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" ', body)
    text = ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>x</title>" + face_css()
            + "<style>html,body{margin:0;background:#888}</style></head><body>"
            "<div style=\"width:1440px;height:900px;position:relative;overflow:hidden\">" + body + "</div>"
            + SCRIPT.partition("window.addEventListener")[0] + FINDS + "</body></html>")
    path = work / f"{board}-{look}.html"
    path.write_text(text, encoding="utf-8")
    return path


def icons(part):
    """(box, colour, ink) of each icon."""
    return [(part.rect(e["rect"]), e["color"], part.ink(inside(e["rect"], -1, -1, -1, -1))) for e in part.els("svg")]


def ribbon(m, pixels):
    origin = m["ribbon"][0]["rect"][:2]
    part, groups = Part(m["ribbon"], origin, pixels), [Part(g, origin, pixels) for g in m["groups"]]
    buttons = [Part(b, origin, pixels) for g in m["groups"] for b in buttons_of(g)]
    return {"rect": part.rect(m["ribbon"][0]["rect"]),
            "buttons": [{"tip": tip, **box(b, b.items[0]), "text": b.texts()[0], "icon": icons(b)[0]}
                        for tip, b in zip(m["tips"], buttons, strict=True)],
            "groups": [{"name": g.items[0]["aria"], "rect": g.rect(g.items[0]["rect"]), "text": g.texts()[-1]} for g in groups],
            "rules": [(part.rect(e["rect"]), e["bg"]) for e in part.els("span") if e["rect"][2] == 1]}


def buttons_of(items):
    """The items of each button among ``items``: it, its icons and its words."""
    starts = [k for k, e in enumerate(items) if e.get("tag") == "button"]
    return [[e for e in items[a:b] if within(e["rect"], items[a]["rect"])]
            for a, b in zip(starts, starts[1:] + [len(items)])]


def within(rect, outer):
    x, y, w, h = rect
    return outer[0] <= x and outer[1] <= y and x + w <= outer[0] + outer[2] + 1 and y + h <= outer[1] + outer[3] + 1


def browser(m, pixels):
    """The rows from Loads to the last one of the combinations, from the list's left and each row's top."""
    rows = []
    for row in m["rows"]:
        part = Part(row["items"], (m["nav"][0], row["items"][0]["rect"][1]), pixels)
        dot = [e for e in part.els("span") if e["rect"][2] == e["rect"][3] == 8]
        rows.append({"rect": part.rect(row["items"][0]["rect"]), "current": row["current"], "bg": row["items"][0]["bg"],
                     "icons": icons(part), "dot": box(part, dot[0]) if dot else None, "texts": part.texts()})
    names = [row["texts"][0][0] for row in rows]
    return rows[names.index("Loads"):next(k for k, name in enumerate(names) if name.startswith("Static"))]


def properties(m, pixels):
    """The head, and the sections, each from the panel's left inside its border and its own top."""
    found = []
    for items in [m["head"], *m["sections"]]:
        part = Part(items, (m["aside"][0], items[0]["rect"][1]), pixels)
        found.append({"name": items[0]["aria"], "rect": part.rect(items[0]["rect"]), "texts": part.texts(),
                      "boxes": [box(part, e) for e in part.els() if e["bw"] == "1px"]})
    return found


def table(m, pixels):
    """The line over the grid, its headings and its first four rows, and the line under it."""
    strip = Part(m["strip"], m["strip"][0]["rect"][:2], pixels)
    head = m["table"][0][0][0]["rect"]
    cells = [[Part(c, head[:2], pixels) for c in row] for row in m["table"][:5]]
    foot = Part(m["foot"], m["foot"][0]["rect"][:2], pixels)
    return {"strip": {"rect": strip.rect(m["strip"][0]["rect"]), "texts": strip.texts(),
                      "buttons": [{**box(strip, b[0]), "icon": icons(Part(b, strip.origin, pixels))[0]}
                                  for b in buttons_of(m["strip"]) if any(e["k"] == "tx" for e in b)]},
            "heads": [{"rect": c.rect(c.items[0]["rect"]), "texts": c.texts()} for c in cells[0]],
            "rows": [[{"rect": c.rect(c.items[0]["rect"]), "bg": c.items[1]["bg"], "texts": c.texts()} for c in row]
                     for row in cells[1:]],
            "foot": {"rect": foot.rect(m["foot"][0]["rect"]), "texts": foot.texts(), "icon": icons(foot)[0]}}


def measured(look, out):
    """What the boards have in ``look``."""
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    found = {}
    for board in BOARDS:
        png = out / f"{board}-{look}.png"
        m = run(page(board, look, work), png, out / "_profile")
        pixels = np.asarray(Image.open(png).convert("RGB"))
        bar = ribbon(m, pixels)
        assert found.setdefault("ribbon", bar) == bar  # the same on both boards
        found[board] = {"browser": browser(m, pixels), "properties": properties(m, pixels), "table": table(m, pixels)}
        print(board, look)
    return found


def write(oracle, dest):
    dest.write_text('"""The Loads tab of the LoadCases and Combinations boards (docs/design/mockups) as Chrome lays it out\n'
                    'and paints it at 100 %, by look, measured by loads_tab_measure.py in headless Edge with the fonts the app\n'
                    'bundles: the ribbon, from its own top left; and by board, the Browser\'s rows of load cases and\n'
                    'combinations, from the list\'s left and each row\'s top, Properties, its head and its sections from the\n'
                    'panel\'s left inside its border and their own tops, and the table of the bottom panel, the line over it and\n'
                    'the one under it from their own top left and the cells from the grid\'s. Rects are (x, y, w, h); a text is\n'
                    '(text, x, y, w, h, baseline, size, weight, family, colour, ink), its ink ((first, last) column, (first,\n'
                    'last) row); an icon is (rect, colour, ink); colours are Chrome\'s computed strings."""\n\n'
                    '# ruff: noqa: E501\n\nORACLE = ' + pprint.pformat(oracle, width=118, sort_dicts=False, compact=True) + "\n",
                    encoding="utf-8", newline="\n")
    print("wrote", dest)


if __name__ == "__main__":
    write({look: measured(look, pathlib.Path(sys.argv[1])) for look in LOOKS}, pathlib.Path(sys.argv[3]))
