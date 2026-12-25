# ruff: noqa
"""Measure U11's mockups (Search, Animate, Animation, TableExport .dc.html) in headless Edge with the
app's bundled fonts, per look at 100 %: for the parts each test holds the app to, the box, the
paint, the words (where each starts, on its baseline) and the icons.

Usage: python -I u11_measure.py OUTDIR FONTDIR DEST   (needs node and Edge; never run by the tests).
Writes DEST (tests/gui_qt/u11_mockup.py), the numbers as Python. All paths absolute. A part is
named by the CSS selector that finds it; "all" gives every match, in document order.
"""
import json
import pathlib
import pprint
import re
import subprocess
import sys

CANVAS = pathlib.Path(r"C:/dev/flexus-planning/ui-design/canvas")
RESOLVE = pathlib.Path(r"C:/dev/flexus-planning/ui-design/tools/resolve.js")
FONTS = pathlib.Path(sys.argv[2])
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
LOOKS = ("daylight", "drafting", "graphite", "midnight")
FACES = {"Space Grotesk": ("SpaceGrotesk", (400, 500, 600, 700)), "Inter": ("Inter", (400, 500, 600, 700)),
         "IBM Plex Sans": ("IBMPlexSans", (400, 500, 600)), "IBM Plex Mono": ("IBMPlexMono", (400, 500, 600)),
         "JetBrains Mono": ("JetBrainsMono", (400, 500, 600))}
NAMES = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}
PICTURE = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1800' height='1100'%3E%3C/svg%3E"
#: screen -> (page size, origin selector or None for the page, {part name: (selector, "one"|"all")})
PARTS = {
    "Search": ((1440, 900), None, {
        "field": ("[role=combobox]", "one"), "popup": ("[role=listbox]", "one"),
        "headings": ("[role=listbox] > [role=presentation]", "all"),
        "options": ("[role=listbox] > [role=option]", "all"),
        "rule": ("[role=listbox] > [role=separator]", "one"),
        "footer": ("[role=listbox] > div:last-child", "one"),
        "animation": ("button:has(> svg + *)", "animation"),
    }),
    "Animation": ((560, 420), "[role=dialog]", {
        "dialog": ("[role=dialog]", "one"), "header": ("header", "one"), "close": ("header button", "one"),
        "rows": ("main > div", "all"), "estimate": ("main > p", "one"),
        "selects": ("select", "all"), "input": ("input[type=text]", "one"),
        "ticks": ("label:has(input[type=checkbox])", "all"), "footer": ("footer", "one"),
        "buttons": ("footer button", "all"),
    }),
    "Animate": ((1440, 900), None, {"dialog": ("[role=dialog]", "one")}),
    "TableExport": ((1440, 900), None, {
        "menu": ("[role=menu]", "one"), "items": ("[role=menu] > [role=menuitem]", "all"),
        "rule": ("[role=menu] > [role=separator]", "one"),
        "export": ("button[aria-label='Export table to CSV']", "one"),
    }),
}

SCRIPT = r"""
<script>
const R = v => Math.round(v * 1000) / 1000;
const cv = document.createElement('canvas').getContext('2d');
function metrics(cs) { cv.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`; const m = cv.measureText('Hx'); return [m.fontBoundingBoxAscent, m.fontBoundingBoxDescent]; }
const rel = (el, o) => { const r = el.getBoundingClientRect(); return [R(r.left - o[0]), R(r.top - o[1]), R(r.width), R(r.height)]; };
function texts(el, o) {
  const out = [], w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) {
    if (!n.textContent.trim()) continue;
    const range = document.createRange(); range.selectNodeContents(n);
    const r = range.getClientRects()[0]; if (!r) continue; const cs = getComputedStyle(n.parentElement), [a, d] = metrics(cs);
    out.push({text: n.textContent.replace(/\s+/g, ' '), x: R(r.left - o[0]), base: R(r.top + a - o[1]), w: R(r.width),
              size: cs.fontSize, weight: cs.fontWeight, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(), color: cs.color});
  }
  return out;
}
function paint(el) {
  const cs = getComputedStyle(el);
  return {bg: cs.backgroundColor, color: cs.color, bw: cs.borderTopWidth, bc: cs.borderTopColor, radius: cs.borderTopLeftRadius, op: cs.opacity, shadow: cs.boxShadow};
}
function describe(el, o) {
  return {rect: rel(el, o), paint: paint(el), texts: texts(el, o),
          icons: [...el.querySelectorAll('svg')].map(s => ({rect: rel(s, o), color: getComputedStyle(s).color, label: s.getAttribute('aria-label')})),
          kbds: [...el.querySelectorAll('kbd')].map(k => ({rect: rel(k, o), paint: paint(k), texts: texts(k, o)}))};
}
const SPEC = __SPEC__;
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const res = {};
  try {
    const originEl = SPEC.origin ? document.querySelector(SPEC.origin) : null;
    const r0 = originEl ? originEl.getBoundingClientRect() : {left: 0, top: 0};
    const o = [r0.left, r0.top];
    for (const [name, [sel, mode]] of Object.entries(SPEC.parts)) {
      if (mode === 'animation') {
        const b = [...document.querySelectorAll('button')].filter(b => b.textContent.trim() === 'Animation');
        res[name] = b.map(x => describe(x, o));
      } else if (mode === 'all') res[name] = [...document.querySelectorAll(sel)].map(x => describe(x, o));
      else { const e = document.querySelector(sel); res[name] = e ? describe(e, o) : null; }
    }
  } catch (e) { res.error = String(e) + ' ' + e.stack; }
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
    (width, height), origin, parts = PARTS[screen]
    out = work / screen
    subprocess.run(["node", str(RESOLVE), str(CANVAS / f"{screen}.dc.html"), str(out)], capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    assert "<<MISSING" not in body, (screen, look)
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>").replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    body = re.sub(r'<img src="[^"]*"', f'<img src="{PICTURE}"', body)
    spec = json.dumps({"origin": origin, "parts": {k: list(v) for k, v in parts.items()}})
    html = ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>x</title><style>html,body{margin:0;background:#888}</style>"
            + face_css() + f"</head><body><div style=\"width:{width}px;height:{height}px;position:relative;overflow:hidden\">" + body + "</div>"
            + SCRIPT.replace("__SPEC__", spec) + "</body></html>")
    f = work / f"{screen}-{look}.html"
    f.write_text(html, encoding="utf-8")
    return f, (width, height)


def run(html, size, profile):
    base = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", f"--user-data-dir={profile}", f"--window-size={size[0] + 26},{size[1] + 93}",
            "--force-device-scale-factor=1", "--virtual-time-budget=20000"]
    dom = subprocess.run(base + ["--dump-dom", html.as_uri()], capture_output=True, text=True, timeout=300, encoding="utf-8").stdout
    m = re.search(r'<pre id="oracle">(.*?)</pre>', dom, re.S)
    import html as h
    result = json.loads(h.unescape(m.group(1)))
    assert 'error' not in result, result['error']
    return result


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1])
    dest = pathlib.Path(sys.argv[3])
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    data = {}
    for screen in PARTS:
        data[screen] = {look: run(*page(screen, look, work), out / "_profile") for look in LOOKS}
    dest.write_text('"""U11\'s mockups (Search, Animate, Animation and TableExport .dc.html in docs/design/mockups) as Chrome lays\n'
                    'them out and paints them at 100 %, per look, measured by u11_measure.py in headless Edge with the fonts the\n'
                    'app bundles. Rects are (x, y, w, h); a text is {text, x, base, w, size, weight, family, color}; colours are\n'
                    'Chrome\'s computed strings. The dialog\'s parts are measured from its own box."""\n\n'
                    '# ruff: noqa: E501\n\nORACLE = ' + pprint.pformat(data, width=110, sort_dicts=False) + "\n", encoding="utf-8")
    print("wrote", dest)
