# ruff: noqa
"""Measure the solid members' boards (Solid and SolidStress .dc.html in docs/design/mockups) in headless
Edge with the app's bundled fonts, per look at 100 %, as results_measure.py measures Main: where each box
and text of the viewport's tools (their Lines | Solid control and its tooltip) and the Normal stress
legend is, from the 3D view's top left inside its border, and the page's picture, cropped to those parts.

Usage: python -I solid_measure.py OUTDIR FONTDIR DEST REFS   (needs node and Edge; never run by the tests).
Writes DEST (tests/gui_qt/solid_mockup.py) and REFS/<screen>-<look>-<part>.png (tests/gui_qt/
solid_reference). All paths absolute. OUTDIR gets the pages and Edge's profile: keep it out of the
repository.
"""
import json
import pathlib
import pprint
import re
import subprocess
import sys

from PIL import Image

DESIGN = pathlib.Path(__file__).resolve().parents[2] / "docs" / "design"
CANVAS = DESIGN / "mockups"
RESOLVE = DESIGN / "tools" / "resolve.js"
FONTS = pathlib.Path(sys.argv[2])
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
LOOKS = ("daylight", "drafting", "graphite", "midnight")
SCREENS = ("Solid", "SolidStress")
FACES = {"Space Grotesk": ("SpaceGrotesk", (400, 500, 600, 700)), "Inter": ("Inter", (400, 500, 600, 700)),
         "IBM Plex Sans": ("IBMPlexSans", (400, 500, 600)), "IBM Plex Mono": ("IBMPlexMono", (400, 500, 600)),
         "JetBrains Mono": ("JetBrainsMono", (400, 500, 600))}
NAMES = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}

SCRIPT = r"""
<script>
function rectOf(r, o) { return [r.left - o[0], r.top - o[1], r.width, r.height].map(v => Math.round(v * 1000) / 1000); }
const cv = document.createElement('canvas').getContext('2d');
function ascent(cs) { cv.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`; return cv.measureText('Hx').fontBoundingBoxAscent; }
function measure(root, origin) {
  const out = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_ALL);
  let n = walker.currentNode;
  while (n) {
    if (n.nodeType === 1) {
      const cs = getComputedStyle(n);
      const r = n.getBoundingClientRect();
      if (r.width > 0 && r.height > 0 && n.tagName.toLowerCase() !== 'path') {
        out.push({k: 'el', tag: n.tagName.toLowerCase(), aria: n.getAttribute('aria-label') || '',
                  role: n.getAttribute('role') || '', checked: n.getAttribute('aria-checked') || '',
                  rect: rectOf(r, origin), bg: cs.backgroundColor,
                  bgi: cs.backgroundImage === 'none' ? '' : cs.backgroundImage,
                  bw: cs.borderTopWidth, bc: cs.borderTopColor, color: cs.color, radius: cs.borderTopLeftRadius,
                  size: cs.fontSize, weight: cs.fontWeight});
      }
    } else if (n.nodeType === 3 && n.textContent.trim()) {
      const range = document.createRange(); range.selectNodeContents(n);
      const p = n.parentElement, cs = getComputedStyle(p);
      for (const r of range.getClientRects()) {
        out.push({k: 'tx', text: n.textContent.trim(), rect: rectOf(r, origin), base: Math.round((r.top + ascent(cs) - origin[1]) * 1000) / 1000,
                  size: cs.fontSize, weight: cs.fontWeight, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(),
                  color: cs.color});
      }
    }
    n = walker.nextNode();
  }
  return out;
}
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const sec = document.querySelector('section[aria-label="3D viewport"]');
  const sr = sec.getBoundingClientRect(), cs = getComputedStyle(sec);
  const bw = parseFloat(cs.borderTopWidth);
  const o = [sr.left + bw, sr.top + bw];
  const q = s => document.querySelector(s);
  const res = {viewport: [sr.left, sr.top, sr.width, sr.height, bw]};
  res.tools = measure(q('[aria-label="Viewport tools"]'), o);
  const tip = q('[role="tooltip"]');
  if (tip) res.tip = measure(tip, o);
  const legend = q('[aria-label^="Colour legend"]');
  if (legend) res.legend = measure(legend, o);
  const pre = document.createElement('pre'); pre.id = 'oracle'; pre.textContent = JSON.stringify(res);
  document.body.appendChild(pre);
  document.title = 'done';
}));
</script>
"""


def face_css():
    rules = []
    for family, (stem, weights) in FACES.items():
        if stem == "SpaceGrotesk":
            rules.append(f"@font-face{{font-family:'{family}';font-weight:300 700;src:url('{(FONTS / 'SpaceGrotesk-Variable.ttf').as_uri()}');}}")
            continue
        for weight in weights:
            path = FONTS / f"{stem}-{NAMES[weight]}.ttf"
            rules.append(f"@font-face{{font-family:'{family}';font-weight:{weight};src:url('{path.as_uri()}');}}")
    return "<style>" + "".join(rules) + "</style>"


def page(screen, look, work):
    out = work / screen
    subprocess.run(["node", str(RESOLVE), str(CANVAS / f"{screen}.dc.html"), str(out)], capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    assert "<<MISSING" not in body, (screen, look)
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>").replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    # No picture of the model under the cards: they are measured over the plain background.
    body = re.sub(r'<img src="[^"]*"', '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" ', body)
    html = ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>x</title><style>html,body{margin:0;background:#888}</style>"
            + face_css() + "</head><body><div style=\"width:1440px;height:900px;position:relative;overflow:hidden\">" + body
            + "</div>" + SCRIPT + "</body></html>")
    f = work / f"{screen}-{look}.html"
    f.write_text(html, encoding="utf-8")
    return f


def run(html, png, profile):
    base = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", f"--user-data-dir={profile}", "--window-size=1466,993",
            "--force-device-scale-factor=1", "--virtual-time-budget=20000"]
    dom = subprocess.run(base + ["--dump-dom", html.as_uri()], capture_output=True, text=True, timeout=300,
                         encoding="utf-8").stdout
    subprocess.run(base + [f"--screenshot={png}", html.as_uri()], capture_output=True, timeout=300)
    m = re.search(r'<pre id="oracle">(.*?)</pre>', dom, re.S)
    import html as h
    return json.loads(h.unescape(m.group(1)))


def rnd(rect):
    return tuple(round(v, 3) for v in rect)


def els(items, tag=None, role=None):
    return [e for e in items if e["k"] == "el" and (tag is None or e["tag"] == tag) and (role is None or e["role"] == role)]


def texts(items):
    return [(e["text"], *rnd(e["rect"]), e["base"], e["size"], int(e["weight"]), e["family"], e["color"])
            for e in items if e["k"] == "tx"]


def tools(items):
    root = items[0]
    group = els(items, role="radiogroup")[0]
    radios = els(items, role="radio")
    return {"rect": rnd(root["rect"]), "bg": root["bg"], "bc": root["bc"], "radius": root["radius"],
            "buttons": {e["aria"]: rnd(e["rect"]) for e in els(items, "button") if e["aria"]},
            "rules": [rnd(e["rect"]) for e in els(items, "span") if e["rect"][2] == 1],
            "rule_color": [e for e in els(items, "span") if e["rect"][2] == 1][0]["bg"],
            "group": {"rect": rnd(group["rect"]), "bg": group["bg"], "bc": group["bc"], "bw": group["bw"],
                      "radius": group["radius"]},
            "radios": [{"text": next(t for t in items if t["k"] == "tx" and t["text"] in ("Lines", "Solid")
                                     and t["rect"][0] >= e["rect"][0] and t["rect"][0] < e["rect"][0] + e["rect"][2])["text"],
                        "rect": rnd(e["rect"]), "checked": e["checked"] == "true", "bg": e["bg"], "radius": e["radius"],
                        "color": e["color"], "size": e["size"], "weight": int(e["weight"])} for e in radios],
            "texts": [t for t in texts(items) if t[0] in ("Lines", "Solid")]}


def tip(items):
    root = items[0]
    return {"rect": rnd(root["rect"]), "bg": root["bg"], "bc": root["bc"], "radius": root["radius"],
            "texts": texts(items)}


def legend(items):
    root = items[0]
    bar = next(e for e in items if e["k"] == "el" and e["bgi"].startswith("linear-gradient"))
    ticks = [e for e in els(items, "span") if e["rect"][2] == 4 and e["rect"][3] == 1]
    return {"rect": rnd(root["rect"]), "bg": root["bg"], "bc": root["bc"], "radius": root["radius"],
            "texts": texts(items), "bar": rnd(bar["rect"]), "bar_radius": bar["radius"], "bar_gradient": bar["bgi"],
            "ticks": [rnd(e["rect"]) for e in ticks], "tick_color": ticks[0]["bg"]}


if __name__ == "__main__":
    out, dest, refs = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[3]), pathlib.Path(sys.argv[4])
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    refs.mkdir(parents=True, exist_ok=True)
    oracle = {}
    for screen in SCREENS:
        for look in LOOKS:
            png = out / f"{screen.lower()}-{look}.png"
            m = run(page(screen, look, work), png, out / "_profile")
            vx, vy, _, _, bw = m["viewport"]
            entry = {"viewport": rnd(m["viewport"]), "tools": tools(m["tools"])}
            crops = {}
            t = entry["tools"]["rect"]
            crops["tools"] = (t[0] - 2, t[1] - 2, t[2] + 4, t[3] + 4)
            if "tip" in m:
                entry["tip"] = tip(m["tip"])
            if "legend" in m:
                entry["legend"] = legend(m["legend"])
                crops["legend"] = entry["legend"]["rect"]
            image = Image.open(png).convert("RGB")
            for name, (x, y, w, h) in crops.items():
                x0, y0 = int(vx + bw + x + 0.5), int(vy + bw + y + 0.5)
                image.crop((x0, y0, x0 + int(round(w)), y0 + int(round(h)))).save(
                    refs / f"{screen.lower()}-{look}-{name}.png", optimize=True)
            oracle[(screen, look)] = entry
            print(screen, look)
    dest.write_text('"""The solid members\' boards (Solid and SolidStress .dc.html in docs/design/mockups) as Chrome lays\n'
                    'them out and paints them at 100 %, per look, measured by solid_measure.py in headless Edge with the\n'
                    'fonts the app bundles: the viewport\'s tools, with the Lines | Solid control and its tooltip, and the\n'
                    'Normal stress legend. Rects are (x, y, w, h) from the 3D view\'s top left inside its border; a text is\n'
                    '(text, x, y, w, h, baseline, size, weight, family, colour); colours are Chrome\'s computed strings."""\n\n'
                    '# ruff: noqa: E501\n\nORACLE = ' + pprint.pformat(oracle, width=110, sort_dicts=False) + "\n",
                    encoding="utf-8", newline="\n")
    print("wrote", dest)
