# ruff: noqa
"""Measure the Envelope board (Envelope.dc.html in docs/design/mockups) in headless Edge with the app's
bundled fonts, per look at 100 %: the study card with its three dropdowns, the labels of member B7's two
peaks, the stepper, the plot's title line and chips, the plot itself at the size it is drawn for, 820 by
150 px, with the points of its curves, and Properties' RESULTS and Study settings. For each text its box,
baseline and font, and where its ink starts and ends in Edge's picture, so that the tests need no picture.

Usage: python -I envelope_measure.py OUTDIR FONTDIR DEST   (needs node and Edge; never run by the tests).
Writes DEST (tests/gui_qt/envelope_mockup.py). All paths absolute. OUTDIR gets the pages, the pictures and
Edge's profile: keep it out of the repository.
"""
import html as html_
import json
import pathlib
import pprint
import re
import subprocess
import sys

import numpy as np
from PIL import Image

DESIGN = pathlib.Path(__file__).resolve().parents[2] / "docs" / "design"
CANVAS = DESIGN / "mockups"
RESOLVE = DESIGN / "tools" / "resolve.js"
FONTS = pathlib.Path(sys.argv[2])
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
LOOKS = ("daylight", "drafting", "graphite", "midnight")
FACES = {"Space Grotesk": ("SpaceGrotesk", (400, 500, 600, 700)), "Inter": ("Inter", (400, 500, 600, 700)),
         "IBM Plex Sans": ("IBMPlexSans", (400, 500, 600)), "IBM Plex Mono": ("IBMPlexMono", (400, 500, 600)),
         "JetBrains Mono": ("JetBrainsMono", (400, 500, 600))}
NAMES = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}

SCRIPT = r"""
<script>
const cv = document.createElement('canvas').getContext('2d');
function ascent(cs) { cv.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`; return cv.measureText('Hx').fontBoundingBoxAscent; }
const round = v => Math.round(v * 1000) / 1000;
function rectOf(r) { return [r.left, r.top, r.width, r.height].map(round); }
function inside(e) { const r = e.getBoundingClientRect(); return [r.left + e.clientLeft, r.top + e.clientTop, e.clientWidth, e.clientHeight].map(round); }
function strokes(paths) {
  return [...paths].map(e => { const cs = getComputedStyle(e); return {d: e.getAttribute('d'), css: [cs.stroke, cs.strokeWidth, cs.strokeDasharray]}; });
}
function measure(root) {
  const out = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_ALL);
  let n = walker.currentNode;
  while (n) {
    if (n.nodeType === 1) {
      const cs = getComputedStyle(n), r = n.getBoundingClientRect();
      if (r.width > 0 && r.height > 0 && !['path', 'text', 'tspan', 'g'].includes(n.tagName.toLowerCase())) {
        out.push({k: 'el', tag: n.tagName.toLowerCase(), aria: n.getAttribute('aria-label') || '',
                  rect: rectOf(r), bg: cs.backgroundColor, bc: cs.borderTopColor, bw: cs.borderTopWidth,
                  radius: cs.borderTopLeftRadius, color: cs.color, size: cs.fontSize, weight: cs.fontWeight, opacity: cs.opacity});
      }
    } else if (n.nodeType === 3 && n.textContent.trim() && n.parentElement.tagName !== 'OPTION') {
      const range = document.createRange(); range.selectNodeContents(n);
      const p = n.parentElement, cs = getComputedStyle(p);
      for (const r of range.getClientRects()) {
        out.push({k: 'tx', text: n.textContent.trim(), rect: rectOf(r), base: round(r.top + ascent(cs)),
                  size: cs.fontSize, weight: cs.fontWeight, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(),
                  color: p.ownerSVGElement ? cs.fill : cs.color});
      }
    }
    n = walker.nextNode();
  }
  return out;
}
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const q = s => document.querySelector(s);
  const view = q('section[aria-label="3D viewport"]'), panel = q('section[aria-label="Increments and plots"]');
  const tab = q('[role="tabpanel"]');
  const res = {viewport: inside(view), card: measure(q('[aria-label="Combination shown"]').closest('div[style*="max-width"]')),
               peaks: [...view.querySelectorAll('div[style*="width:0;height:0"]')].map(e => ({at: rectOf(e.getBoundingClientRect()), items: measure(e)})),
               strip: measure(panel.children[0]), title: measure(tab.children[0]), plot: measure(tab.querySelector('svg[role="img"]')),
               glyphs: strokes(tab.children[0].querySelectorAll('svg path')), curves: strokes(tab.querySelectorAll('svg[role="img"] path[stroke-linejoin]')),
               aside: inside(q('aside')), results: measure(q('section[aria-label="Results, Strength envelope"]')),
               settings: measure(q('section[aria-label="Study settings"]'))};
  const pre = document.createElement('pre'); pre.id = 'oracle'; pre.textContent = JSON.stringify(res);
  document.body.appendChild(pre);
  document.title = 'done';
}));
</script>
"""


def face_css():
    rules = []
    for family, (stem, weights) in FACES.items():
        if stem == "SpaceGrotesk":  # one file, with a weight axis
            rules.append(f"@font-face{{font-family:'{family}';font-weight:300 700;"
                         f"src:url('{(FONTS / 'SpaceGrotesk-Variable.ttf').as_uri()}');}}")
            continue
        for weight in weights:
            path = FONTS / f"{stem}-{NAMES[weight]}.ttf"
            rules.append(f"@font-face{{font-family:'{family}';font-weight:{weight};src:url('{path.as_uri()}');}}")
    return "<style>" + "".join(rules) + "</style>"


#: The plot at the size its numbers are in, whether or not its panel is as wide.
EXTRA = ("<style>html,body{margin:0;background:#888}svg[role=\"img\"]{width:820px!important;min-width:0!important;"
         "height:150px!important}div:has(> svg[role=\"img\"]){overflow:visible!important}</style>")


def page(look, work):
    out = work / "Envelope"
    subprocess.run(["node", str(RESOLVE), str(CANVAS / "Envelope.dc.html"), str(out)], capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    assert "<<MISSING" not in body, look
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>").replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    body = re.sub(r'<img src="[^"]*"', '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" ', body)
    text = ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>x</title>" + face_css() + "</head><body>"
            "<div style=\"width:1440px;height:900px;position:relative;overflow:hidden\">" + body + "</div>" + EXTRA + SCRIPT
            + "</body></html>")
    path = work / f"Envelope-{look}.html"
    path.write_text(text, encoding="utf-8")
    return path


def run(page_, png, profile, size=(1466, 993)):
    """What ``page_`` measures of itself in a window of ``size``, with its picture written to ``png``."""
    base = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--disable-lcd-text", f"--user-data-dir={profile}", "--window-size={},{}".format(*size),
            "--force-device-scale-factor=1", "--virtual-time-budget=20000"]
    dom = subprocess.run(base + ["--dump-dom", page_.as_uri()], capture_output=True, text=True, timeout=300,
                         encoding="utf-8").stdout
    subprocess.run(base + [f"--screenshot={png}", page_.as_uri()], capture_output=True, timeout=300)
    return json.loads(html_.unescape(re.search(r'<pre id="oracle">(.*?)</pre>', dom, re.S).group(1)))


def ink_in(pixels, box, threshold=48):
    """((first, last) column, (first, last) row) of the ink in ``box`` (x0, y0, x1, y1) of ``pixels``: what
    is far from the commonest colour, as tests/gui_qt/pictures.ink finds it."""
    x0, y0, x1, y1 = box
    part = pixels[y0:y1, x0:x1].astype(int)
    colours, counts = np.unique(part.reshape(-1, 3), axis=0, return_counts=True)
    flags = np.abs(part - colours[counts.argmax()]).max(axis=2) > threshold
    rows, columns = np.flatnonzero(flags.any(axis=1)), np.flatnonzero(flags.any(axis=0))
    if not len(rows):
        return None
    return (x0 + int(columns[0]), x0 + int(columns[-1])), (y0 + int(rows[0]), y0 + int(rows[-1]))


class Part:
    """What was measured of one part of the page, from the point ``origin``."""

    def __init__(self, items, origin, pixels):
        self.items, self.origin, self.pixels = items, origin, pixels

    def rect(self, rect):
        return tuple(round(v - o, 3) for v, o in zip(rect, (*self.origin, 0, 0)))

    def ink(self, box, threshold=48):
        """The ink in ``box`` of the page, from the origin."""
        found = ink_in(self.pixels, box, threshold)
        return found and tuple(tuple(round(v - o, 2) for v in ends) for ends, o in zip(found, self.origin))

    def els(self, tag=None, test=lambda e: True):
        return [e for e in self.items if e["k"] == "el" and (tag is None or e["tag"] == tag) and test(e)]

    def texts(self):
        """(text, x, y, w, h, baseline, size, weight, family, colour, ink) of each, its ink looked for
        a little round its box, or for a subscript, which other text is near, in the box alone."""
        found = []
        for e in self.items:
            if e["k"] == "tx":
                x, y, w, h = e["rect"]
                box = int(x) - 2, int(y) - 1, int(x) + int(w) + 4, int(y) + int(h) + 2
                if float(e["size"][:-2]) < 10:
                    box = int(x) + 1, int(y), int(x) + int(w) + 1, int(y) + int(h)
                found.append((e["text"], *self.rect(e["rect"]), round(e["base"] - self.origin[1], 3), e["size"],
                              int(e["weight"]), e["family"], e["color"], self.ink(box)))
        return found


def box(part, e):
    return {"rect": part.rect(e["rect"]), "bg": e["bg"], "bc": e["bc"], "bw": e["bw"], "radius": e["radius"]}


def inside(rect, left, top, right, bottom):
    """The box of whole px that is ``rect`` less so many px at each side."""
    x, y, w, h = rect
    return int(x) + left, int(y) + top, int(x + w) - right, int(y + h) - bottom


def card(items, view, pixels):
    """The card, with the ink of each select's text, between its icon or its edge and its chevron, and of
    the chevrons."""
    part = Part(items, view[:2], pixels)
    return {**box(part, items[0]), "texts": part.texts(),
            "selects": [{"name": e["aria"], **box(part, e), "size": e["size"], "weight": int(e["weight"]),
                         "ink": part.ink(inside(e["rect"], 9 if k else 30, 3, 26 if k == 1 else 28, 3))}
                        for k, e in enumerate(part.els("select"))],
            "chevrons": [(part.rect(e["rect"]), part.ink(inside(e["rect"], -1, -1, -1, -1), 16))
                         for e in part.els("svg") if e["rect"][2] == 14]}


def peak(found, pixels):
    """A label from the point of the diagram it is for: its stem, dot and chip."""
    part = Part(found["items"], found["at"][:2], pixels)
    spans = part.els("span")
    chip = next(e for e in spans if e["rect"][3] == 22 or e["rect"][3] == 20)
    dots = [e for e in spans if e["rect"][2] == e["rect"][3] == 10]
    return {"chip": box(part, chip), "dot": box(part, dots[0]) if dots else None,
            "stem": part.rect(next(e for e in spans if 1 in e["rect"][2:])["rect"]), "texts": part.texts()}


def strip(items, pixels):
    part = Part(items, items[0]["rect"][:2], pixels)
    spans = part.els("span")
    track, done = [e for e in spans if e["rect"][3] == 4][:1], [e for e in spans if e["rect"][3] == 4][1:]
    return {"rect": part.rect(items[0]["rect"]),
            "buttons": {e["aria"]: {"rect": part.rect(e["rect"]), "bg": e["bg"], "color": e["color"], "opacity": e["opacity"]}
                        for e in part.els("button")},
            "track": box(part, track[0]), "done": [box(part, e) for e in done],
            "ticks": [part.rect(e["rect"]) for e in spans if e["rect"][2] == 1 and e["rect"][3] == 5],
            "tick_color": next(e["bg"] for e in spans if e["rect"][2] == 1 and e["rect"][3] == 5),
            "thumb": box(part, next(e for e in spans if e["rect"][2] == e["rect"][3] == 14)), "texts": part.texts()}


def title(items, glyphs, pixels):
    part = Part(items, items[0]["rect"][:2], pixels)
    return {"rect": part.rect(items[0]["rect"]), "texts": part.texts(),
            "chips": [box(part, e) for e in part.els("span") if e["rect"][3] == 22],
            "glyphs": [(part.rect(e["rect"]), tuple(g["css"])) for e, g in zip(part.els("svg"), glyphs)]}


#: Points of the plot, in its own px, whose colour says how it is drawn: the band where it sags and where it
#: hogs, on either side of a curve; the band of the strip under it; and the card.
SAMPLES = {"sagging": (432, 55), "hogging": (80, 30), "strip above": (760, 91), "strip below": (100, 103), "card": (810, 60)}


def plot(items, curves, pixels):
    svg = next(e for e in items if e["tag"] == "svg")
    x, y = svg["rect"][:2]
    part = Part(items, (x, y), pixels)
    return {"texts": part.texts(), "circles": [part.rect(e["rect"]) for e in part.els("circle")],
            "strokes": [tuple(e["css"]) for e in curves],
            "samples": {name: ((px, py), tuple(int(v) for v in pixels[int(y) + py, int(x) + px]))
                        for name, (px, py) in SAMPLES.items()}}


def points(curves):
    """The points of the curves, which are the same in every look, in the order of their strokes."""
    return [tuple((float(x), float(y)) for x, y in re.findall(r"([\d.]+) ([\d.]+)", e["d"])) for e in curves]


def table(items, aside, pixels):
    """A section of Properties, from the left of its text and its own top."""
    part = Part(items, (aside[0], items[0]["rect"][1]), pixels)
    return {"rect": part.rect(items[0]["rect"]), "texts": part.texts()}


if __name__ == "__main__":
    out, dest = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[3])
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    oracle = {}
    for look in LOOKS:
        png = out / f"envelope-{look}.png"
        m = run(page(look, work), png, out / "_profile")
        pixels = np.asarray(Image.open(png).convert("RGB"))
        oracle[look] = {"viewport": tuple(m["viewport"]), "card": card(m["card"], m["viewport"], pixels),
                        "peaks": [peak(p, pixels) for p in m["peaks"]], "strip": strip(m["strip"], pixels),
                        "title": title(m["title"], m["glyphs"], pixels), "plot": plot(m["plot"], m["curves"], pixels),
                        "aside": tuple(m["aside"]), "results": table(m["results"], m["aside"], pixels),
                        "settings": table(m["settings"], m["aside"], pixels)}
        print(look)
    dest.write_text('"""The Envelope board (Envelope.dc.html in docs/design/mockups) as Chrome lays it out and paints it at\n'
                    '100 %, per look, measured by envelope_measure.py in headless Edge with the fonts the app bundles. The\n'
                    'study card is from the 3D view\'s top left inside its border, each peak\'s label from its point, the\n'
                    'stepper, the plot\'s title line and the plot (820 by 150 px) from their own top left, and the sections\n'
                    'of Properties from the panel\'s left inside its border and their own top. Rects are (x, y, w, h); a text\n'
                    'is (text, x, y, w, h, baseline, size, weight, family, colour, ink), its ink ((first, last) column,\n'
                    '(first, last) row); colours are Chrome\'s computed strings. CURVES are the points of the plot\'s\n'
                    'curves, in px, in the order of each look\'s strokes, (colour, width, dashes)."""\n\n'
                    '# ruff: noqa: E501\n\nCURVES = ' + pprint.pformat(points(m["curves"]), width=118, compact=True)
                    + "\n\nORACLE = " + pprint.pformat(oracle, width=118, sort_dicts=False, compact=True) + "\n",
                    encoding="utf-8", newline="\n")
    print("wrote", dest)
