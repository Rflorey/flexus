# ruff: noqa
"""Measure what the S2 boards (docs/design/mockups: DesignCode, MemberDesign, MemberDesignAisc and
DesignPanels) have of the design data, in headless Edge with the app's bundled fonts, per look at 100 %: the
ribbon's Design page, the Browser's Design row, Properties, the card and the chips over the 3D view, the
stepper's strip, the Member design table, and the list of steel grades. For each text its box, baseline and
font, and where its ink starts and ends in Edge's picture, as envelope_measure.py does, whose parts this uses.

Usage: python -I design_measure.py OUTDIR FONTDIR DEST   (needs node and Edge; never run by the tests).
Writes DEST (tests/gui_qt/design_mockup.py). All paths absolute. OUTDIR gets the pages, the pictures and
Edge's profile: keep it out of the repository, and give no other run the same one.
"""
import pathlib
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from envelope_measure import CANVAS, LOOKS, RESOLVE, SCRIPT, Part, box, face_css, inside, run  # noqa: E402
import loads_tab_measure as loads_tab  # noqa: E402
from loads_tab_measure import buttons_of, icons  # noqa: E402

BOARDS = "DesignCode", "MemberDesign", "MemberDesignAisc"
#: The size of each board, in px.
WINDOW, PANELS = (1440, 900), (1984, 760)
START = """
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const all = (root, s) => [...root.querySelectorAll(s)], q = s => document.querySelector(s);
  const sections = root => all(root, 'section').map(e => measure(e));
"""
END = """
  const pre = document.createElement('pre'); pre.id = 'oracle'; pre.textContent = JSON.stringify(res);
  document.body.appendChild(pre);
}));
</script>
"""
FINDS = r"""
  const ribbon = q('[aria-label="Design ribbon"]'), aside = q('aside'), view = q('section[aria-label="3D viewport"]');
  const nav = q('nav[aria-label="Browser"]'), tab = q('[role="tabpanel"]');
  const card = view.querySelector('div[style*="max-width"]');
  const res = {ribbon: measure(ribbon), groups: all(ribbon, '[role=group]').map(e => measure(e)),
               tips: all(ribbon, '[role=group] button').map(e => [e.title, e.getAttribute('aria-pressed') === 'true']),
               nav: inside(nav), view: inside(view),
               rows: all(nav, 'li > button').map(e => ({current: e.getAttribute('aria-current') === 'true', items: measure(e)})),
               card: measure(card), lines: strokes(card.querySelectorAll('svg path')),
               chips: all(view, 'div[style*="width:0;height:0"]').map(e => ({at: rectOf(e.getBoundingClientRect()), items: measure(e)})),
               strip: measure(q('[aria-label="Members to look at stepper"]').parentElement),
               aside: inside(aside), sections: sections(aside), head: measure(aside.children[1]),
               table: q('table') && {bar: measure(tab.children[0]), over: measure(tab.children[1]),
                                     rows: all(tab, 'tr').map(e => [...e.children].map(c => measure(c))),
                                     foot: measure(tab.children[tab.children.length - 1])}};
"""
PANEL_FINDS = r"""
  const res = {panels: all(document, 'section').filter(e => e.querySelector('[role="tablist"]')).map(e => {
                 const list = e.querySelector('[role="listbox"]');
                 return {name: e.getAttribute('aria-label'), rect: rectOf(e.getBoundingClientRect()),
                         sections: sections(e), list: list && {items: measure(list), inside: inside(list),
                         options: all(list, '[role="option"]').map(o => measure(o)),
                         heads: [...list.children].filter(o => !o.matches('[role="option"]')).map(o => measure(o))}}; })};
"""


def page(board, look, work, size, finds):
    out = work / board
    subprocess.run(["node", str(RESOLVE), str(CANVAS / f"{board}.dc.html"), str(out)], capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    assert "<<MISSING" not in body, look
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>").replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    body = re.sub(r'<img src="[^"]*"', '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" ', body)
    text = ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>x</title>" + face_css()
            + "<style>html,body{margin:0;background:#888}</style></head><body>"
            f"<div style=\"width:{size[0]}px;height:{size[1]}px;position:relative;overflow:hidden\">" + body + "</div>"
            + SCRIPT.partition("window.addEventListener")[0] + START + finds + END + "</body></html>")
    path = work / f"{board}-{look}.html"
    path.write_text(text, encoding="utf-8")
    return path


def look_at(board, look, out, size, finds):
    """What a board has in ``look``, and its picture."""
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    png = out / f"{board}-{look}.png"
    found = run(page(board, look, work, size, finds), png, out / f"_profile-{look}", (size[0] + 26, size[1] + 93))
    return found, np.asarray(Image.open(png).convert("RGB"))


def clear(part, text, by=3):
    """``text`` of ``part`` with its ink looked for from ``by`` px under the top of its box, clear of what is over
    it: the tail of a "g", or the edge of a chip."""
    x, y, w, h = text[1] + part.origin[0], text[2] + part.origin[1], *text[3:5]
    return (*text[:-1], part.ink((int(x) - 2, int(y) + by, int(x) + int(w) + 4, int(y) + int(h) + 2)))


def ribbon(m, pixels):
    """The ribbon's page, and which of its buttons is on."""
    found = loads_tab.ribbon({**m, "tips": [tip for tip, _ in m["tips"]]}, pixels)
    for button, (_, on) in zip(found["buttons"], m["tips"], strict=True):
        button["on"] = on
    part = Part([], m["ribbon"][0]["rect"][:2], pixels)
    for group in found["groups"]:
        group["text"] = clear(part, group["text"])
    return found


def browser(m, pixels):
    """The Browser's Design row, from the list's left and its own top."""
    row = next(row for row in m["rows"] if any(e.get("text") == "Design" for e in row["items"]))
    part = Part(row["items"], (m["nav"][0], row["items"][0]["rect"][1]), pixels)
    return {"rect": part.rect(row["items"][0]["rect"]), "current": row["current"], "icons": icons(part), "texts": part.texts()}


def properties(m, pixels):
    """The head, and the sections, each from the panel's left inside its border and its own top."""
    found = loads_tab.properties(m, pixels)
    for entry, items in zip(found, [m["head"], *m["sections"]], strict=True):
        part = Part(items, (m["aside"][0], items[0]["rect"][1]), pixels)
        entry["icons"] = icons(part)
        if items is m["head"]:
            entry["texts"][1] = clear(part, entry["texts"][1])
    return found


def card(m, pixels):
    """The card over the view, from the view's corner: its box and texts, the bars before the counts, and the
    pieces of line before what is said of a wave, with their strokes."""
    part = Part(m["card"], m["view"][:2], pixels)
    lines = [part.rect(e["rect"]) for e in part.els("svg")]
    return {**box(part, m["card"][0]), "texts": part.texts(),
            "bars": [box(part, e) for e in part.els("span") if e["rect"][3] == 5],
            "lines": [(rect, tuple(stroke["css"])) for rect, stroke in zip(lines, m["lines"], strict=True)]}


def chip(found, pixels):
    """A chip on a wave from the point it is for: its box, its stem and its words."""
    part = Part(found["items"], found["at"][:2], pixels)
    stem, body = part.els("span")
    return {"stem": (part.rect(stem["rect"]), stem["bg"]), "chip": box(part, body),
            "texts": [clear(part, text, 1) for text in part.texts()]}


def strip(m, pixels):
    """The stepper's strip, from its own top left."""
    part = Part(m["strip"], m["strip"][0]["rect"][:2], pixels)
    spans = part.els("span")
    bars = [e for e in spans if e["rect"][3] == 4]
    return {"rect": part.rect(m["strip"][0]["rect"]),
            "buttons": {e["aria"]: {"rect": part.rect(e["rect"]), "bg": e["bg"], "color": e["color"], "opacity": e["opacity"]}
                        for e in part.els("button")},
            "bars": [box(part, e) for e in bars],
            "thumb": [box(part, e) for e in spans if e["rect"][2] == e["rect"][3] == 14],
            "icons": icons(part), "texts": part.texts()}


def ruled(part, e):
    """The rule at the foot of the element ``e`` of ``part``, 1 px high, and the colour it is painted in."""
    x, y, w, h = e["rect"]
    r, g, b = pixels_at(part, x + w / 2, y + h - 1)
    x, y, w, h = part.rect(e["rect"])
    return (x, y + h - 1, w, 1), f"rgb({r}, {g}, {b})"


def pixels_at(part, x, y):
    return (int(v) for v in part.pixels[int(y), int(x)])


def table(m, pixels):
    """The line over the grid; the line of headings over its columns, with the rule under each; its headings and
    its rows, from the grid's top left; and the line under it."""
    found = m["table"]
    bar = Part(found["bar"], found["bar"][0]["rect"][:2], pixels)
    head = found["rows"][0][0][0]["rect"]
    over = Part(found["over"], found["over"][0]["rect"][:2], pixels)
    foot = Part(found["foot"], found["foot"][0]["rect"][:2], pixels)
    cells = [[Part(c, head[:2], pixels) for c in row] for row in found["rows"]]
    return {"bar": {"rect": bar.rect(found["bar"][0]["rect"]), "texts": bar.texts(),
                    "buttons": [{**box(bar, b[0]), "icon": icons(Part(b, bar.origin, pixels))[0]}
                                for b in buttons_of(found["bar"])],
                    "filter": next(box(bar, e) for e in bar.els("input")), "icons": icons(bar)},
            "over": {"rect": over.rect(found["over"][0]["rect"]), "texts": over.texts(),
                     "rules": [ruled(over, e) for e in over.els("span") if e["rect"][3] == 20]},
            "heads": [{"rect": c.rect(c.items[0]["rect"]), "texts": c.texts(), "icons": icons(c)} for c in cells[0]],
            "rows": [[{"rect": c.rect(c.items[0]["rect"]), "bg": c.items[1]["bg"], "texts": c.texts(), "icons": icons(c)}
                      for c in row] for row in cells[1:]],
            "foot": {"rect": foot.rect(found["foot"][0]["rect"]), "texts": foot.texts(), "icons": icons(foot)}}


def panel(found, pixels):
    """A panel's sections, as properties() has them; and the list open in it, from the left of the row it opens
    under and the foot of the box."""
    left, top = found["rect"][0] + 1, found["rect"][1]
    sections = []
    for items in found["sections"]:
        part = Part(items, (left, items[0]["rect"][1]), pixels)
        entry = {"name": items[0]["aria"], "rect": part.rect(items[0]["rect"])}
        if not found["list"]:  # which hides what is under it
            entry |= {"texts": part.texts(), "icons": icons(part), "boxes": [box(part, e) for e in part.els() if e["bw"] == "1px"]}
        sections.append(entry)
    if not found["list"]:
        return {"sections": sections}
    items = found["list"]["items"]
    part = Part(items, items[0]["rect"][:2], pixels)
    select = next(e for s in found["sections"] for e in s if e.get("tag") == "select")

    def row(items):
        its = Part(items, part.origin, pixels)
        return {**box(its, items[0]), "texts": its.texts()}

    return {"sections": sections, "list": {**box(part, items[0]), "under": Part([], select["rect"][:2], pixels).rect(items[0]["rect"]),
                                           "heads": [row(h) for h in found["list"]["heads"]],
                                           "options": [row(o) for o in found["list"]["options"]]}}


def measured(look, out):
    """What the boards have in ``look``."""
    found = {}
    for board in BOARDS:
        m, pixels = look_at(board, look, out, WINDOW, FINDS)
        found[board] = {"ribbon": ribbon(m, pixels), "browser": browser(m, pixels), "properties": properties(m, pixels),
                        "card": card(m, pixels), "chips": [chip(c, pixels) for c in m["chips"]], "strip": strip(m, pixels)}
        if m["table"]:
            found[board]["table"] = table(m, pixels)
        print(board, look)
    m, pixels = look_at("DesignPanels", look, out, PANELS, PANEL_FINDS)
    found["DesignPanels"] = {p["name"]: panel(p, pixels) for p in m["panels"]}
    print("DesignPanels", look)
    return found


def laid_out(value, inside=0):
    """``value`` as Python source: a text or a rect on one line, and a list or a dict where there is room for it,
    else a line for each thing it holds, a blank further in than itself. pprint's many blanks would make the file
    three times as long."""
    line = repr(value)
    if inside + len(line) <= 116 or not isinstance(value, (dict, list)):
        return line
    named = isinstance(value, dict)
    held = [" " * (inside + 1) + (f"{key!r}: " if named else "") + laid_out(value[key] if named else key, inside + 1)
            for key in value]
    return "[{"[named] + "\n" + ",\n".join(held) + "]}"[named]


def write(oracle, dest):
    dest.write_text('"""The design data of the S2 boards (docs/design/mockups: DesignCode, MemberDesign, MemberDesignAisc and\n'
                    'DesignPanels) as Chrome lays it out and paints it at 100 %, by look and by board, measured by\n'
                    'design_measure.py in headless Edge with the fonts the app bundles: the ribbon and the stepper\'s strip,\n'
                    'from their own top left; the Browser\'s Design row, from the list\'s left and its own top; Properties, its\n'
                    'head and its sections from the panel\'s left inside its border and their own tops; the card over the view\n'
                    'from the view\'s corner, and each chip from the point it is for; the Member design table, its lines from\n'
                    'their own top left and the cells from the grid\'s; and the list of grades from its own corner. Rects are\n'
                    '(x, y, w, h); a text is (text, x, y, w, h, baseline, size, weight, family, colour, ink), its ink ((first,\n'
                    'last) column, (first, last) row); an icon is (rect, colour, ink); colours are Chrome\'s computed\n'
                    'strings."""\n\n'
                    '# ruff: noqa: E501\n\nORACLE = ' + laid_out(oracle) + "\n",
                    encoding="utf-8", newline="\n")
    print("wrote", dest)


if __name__ == "__main__":
    with ThreadPoolExecutor(len(LOOKS)) as pool:  # an Edge for each look, with a profile of its own
        found = list(pool.map(lambda look: measured(look, pathlib.Path(sys.argv[1])), LOOKS))
    write(dict(zip(LOOKS, found)), pathlib.Path(sys.argv[3]))
