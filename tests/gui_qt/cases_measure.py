# ruff: noqa
"""Measure what the LoadCases and Combinations boards (docs/design/mockups) say of the loads that the model
is shown with, in headless Edge with the app's bundled fonts, per look at 100 %: the card over the 3D view, the
stepper, and the line over the table. For each text its box, baseline and font, and where its ink starts and
ends in Edge's picture, as envelope_measure.py does, whose parts this uses.

Usage: python -I cases_measure.py OUTDIR FONTDIR DEST   (needs node and Edge; never run by the tests).
Writes DEST (tests/gui_qt/cases_mockup.py). All paths absolute. OUTDIR gets the pages, the pictures and Edge's
profile: keep it out of the repository, and give no other run the same one.
"""
import pathlib
import pprint
import re
import subprocess
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from envelope_measure import CANVAS, LOOKS, RESOLVE, SCRIPT, Part, box, face_css, inside, run, strip  # noqa: E402

BOARDS = {"LoadCases": "Current load case", "Combinations": "Combination shown"}
FINDS = r"""
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const q = s => document.querySelector(s);
  const panel = q('section[aria-label="Increments and tables"]');
  const res = {viewport: inside(q('section[aria-label="3D viewport"]')),
               card: measure(q('[aria-label="%s"]').closest('div[style*="max-width"]')),
               strip: measure(panel.children[0]), table: measure(q('[role="tabpanel"]').children[0])};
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
            + SCRIPT.partition("window.addEventListener")[0] + FINDS % BOARDS[board] + "</body></html>")
    path = work / f"{board}-{look}.html"
    path.write_text(text, encoding="utf-8")
    return path


def card(items, view, pixels):
    """The card, its select with its text's ink and its chevron, and the two choices beside it."""
    part = Part(items, view[:2], pixels)
    select, group = part.els("select")[0], [e for e in part.els("div") if e["aria"] == "Loads shown"]
    chevron = next(e for e in part.els("svg") if e["rect"][2] == 14)
    return {**box(part, items[0]), "texts": part.texts(),
            "select": {**box(part, select), "size": select["size"], "weight": int(select["weight"]),
                       "ink": part.ink(inside(select["rect"], 7, 3, 28, 3))},
            "chevron": (part.rect(chevron["rect"]), part.ink(inside(chevron["rect"], -1, -1, -1, -1), 16)),
            "choices": [box(part, e) for e in group + part.els("button")]}


def table(items, pixels):
    """The line over the table: its words, the (i) and the filter's box."""
    part = Part(items, items[0]["rect"][:2], pixels)
    return {"rect": part.rect(items[0]["rect"]), "texts": part.texts()[:2],
            "info": part.rect(part.els("svg")[0]["rect"]),
            "filter": part.rect(next(e for e in part.els() if e["bw"] == "1px")["rect"])}


if __name__ == "__main__":
    out, dest = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[3])
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    oracle = {}
    for board in BOARDS:
        for look in LOOKS:
            png = out / f"{board}-{look}.png"
            m = run(page(board, look, work), png, out / "_profile")
            pixels = np.asarray(Image.open(png).convert("RGB"))
            oracle.setdefault(board, {})[look] = {
                "viewport": tuple(m["viewport"]), "card": card(m["card"], m["viewport"], pixels),
                "strip": strip(m["strip"], pixels), "table": table(m["table"], pixels)}
            print(board, look)
    dest.write_text('"""The card over the 3D view, the stepper and the line over the table of the LoadCases and Combinations\n'
                    'boards (docs/design/mockups) as Chrome lays them out and paints them at 100 %, by board and look, measured\n'
                    'by cases_measure.py in headless Edge with the fonts the app bundles. The card is from the 3D view\'s top left\n'
                    'inside its border, the stepper and the table\'s line from their own. Rects are (x, y, w, h); a text is (text,\n'
                    'x, y, w, h, baseline, size, weight, family, colour, ink), its ink ((first, last) column, (first, last) row);\n'
                    'colours are Chrome\'s computed strings."""\n\n'
                    '# ruff: noqa: E501\n\nORACLE = ' + pprint.pformat(oracle, width=118, sort_dicts=False, compact=True) + "\n",
                    encoding="utf-8", newline="\n")
    print("wrote", dest)
