# ruff: noqa
"""Measure the Undo mockup (Undo.dc.html; U10 holds the app to it) in headless Edge with the app's
bundled fonts, per look, at 100 % on a 1440 by 900 page: the tab row's Undo and Redo and the rule
after them, the Undo tooltip, the study card's "Out of date" row (chip, note, Run and Undo), the
Browser's study row (its second line and dot), another study's loop mark and a RESULTS row,
Properties' note and a result value, the plot's note and the diagram key's colours.

Usage: python -I undo_measure.py OUTDIR FONTDIR DEST   (needs node and Edge; never run by the tests).
Writes DEST (tests/gui_qt/undo_mockup.py), the numbers as Python, and OUTDIR/reference/undo-<look>.png.
All paths absolute. Edge draws the page's picture as a transparent SVG of its own shape.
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

SCRIPT = r"""
<script>
const R = v => Math.round(v * 1000) / 1000;
const rel = (el, o) => { const r = el.getBoundingClientRect(); return [R(r.left - o[0]), R(r.top - o[1]), R(r.width), R(r.height)]; };
const cv = document.createElement('canvas').getContext('2d');
function metrics(cs) { cv.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`; const m = cv.measureText('Hx'); return [m.fontBoundingBoxAscent, m.fontBoundingBoxDescent]; }
function texts(el, o) {
  const out = [], w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) {
    if (!n.textContent.trim()) continue;
    const range = document.createRange(); range.selectNodeContents(n);
    const r = range.getClientRects()[0], cs = getComputedStyle(n.parentElement), [a, d] = metrics(cs);
    out.push({text: n.textContent.replace(/\s+/g, ' '), x: R(r.left - o[0]), base: R(r.top + a - o[1]), w: R(r.width),
              size: cs.fontSize, weight: cs.fontWeight, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(), color: cs.color});
  }
  return out;
}
function paint(el) {
  const cs = getComputedStyle(el);
  return {bg: cs.backgroundColor, color: cs.color, bw: cs.borderTopWidth, bc: cs.borderTopColor, radius: cs.borderTopLeftRadius, op: cs.opacity, shadow: cs.boxShadow, pad: cs.paddingTop + ' ' + cs.paddingRight + ' ' + cs.paddingBottom + ' ' + cs.paddingLeft};
}
function icon(el, o) { const s = el.querySelector('svg'); return s ? {rect: rel(s, o), color: getComputedStyle(s).color} : null; }
const find = (sel, re) => [...document.querySelectorAll(sel)].find(e => re.test(e.textContent.trim()));
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const res = {}, W = [0, 0];
  try {
  const group = document.querySelector('[role=group][aria-label="Undo and redo"]');
  const undo = group.querySelector('button[aria-label=Undo]'), redo = group.querySelector('button[aria-label^=Redo]');
  const tip = document.getElementById('fx-undo-tip'), rule = group.nextElementSibling;
  const tabs = document.querySelector('[role=tablist]');
  res.undo = {rect: rel(undo, W), paint: paint(undo), icon: icon(undo, W)};
  res.redo = {rect: rel(redo, W), paint: paint(redo), icon: icon(redo, W)};
  res.rule = {rect: rel(rule, W), paint: paint(rule)};
  res.tip = {rect: rel(tip, W), paint: paint(tip), texts: texts(tip, W)};
  const run = document.querySelector('button[aria-label*="Run"]');
  // The study card's row.
  const chip = find('span', /^Out of date$/), row = chip.parentElement, card = row.parentElement;
  const ro = [row.getBoundingClientRect().left, row.getBoundingClientRect().top];
  res.card = {rect: rel(card, W), paint: paint(card)};
  res.row = {rect: rel(row, W)};
  res.chip = {rect: rel(chip, ro), paint: paint(chip), texts: texts(chip, ro), icon: icon(chip, ro)};
  const note = find('span', /^The model changed after this run\.$/);
  res.note = {rect: rel(note, ro), texts: texts(note, ro)};
  const buttons = [...row.querySelectorAll('button')];
  res.buttons = buttons.map(b => ({rect: rel(b, ro), paint: paint(b), texts: texts(b, ro), icon: icon(b, ro), title: b.getAttribute('title')}));
  // The Browser.
  const nav = document.querySelector('nav[aria-label="Browser"]'), nr = nav.getBoundingClientRect(), no = [nr.left, nr.top];
  const line = [...nav.querySelectorAll('span')].find(s => s.textContent.trim() === 'Out of date · press Run (F5)');
  const current = line.closest('button');
  const dot = [...current.querySelectorAll('span')].find(s => s.getAttribute('aria-hidden') && getComputedStyle(s).borderRadius === '50%');
  res.study = {rect: rel(current, no), paint: paint(current), texts: texts(current, no), dot: {rect: rel(dot, no), bg: getComputedStyle(dot).backgroundColor}};
  const marks = [...nav.querySelectorAll('svg[aria-label="Out of date"]')];
  res.marks = marks.map(m => ({rect: rel(m, no), color: getComputedStyle(m).color}));
  const results = nav.querySelector('ul[aria-label^="Results of the last run"]');
  res.results = [...results.querySelectorAll('button')].map(b => ({rect: rel(b, no), texts: texts(b, no), icons: [...b.querySelectorAll('svg')].map(s => ({rect: rel(s, no), color: getComputedStyle(s).color}))}));
  // Properties.
  const props = document.querySelector('aside[aria-label="Properties"]'), pr = props.getBoundingClientRect(), po = [pr.left, pr.top];
  const sec = props.querySelector('section[aria-label^="Results, SLS-1"]');
  const pnote = [...sec.querySelectorAll('p')].find(p => /From the last run/.test(p.textContent));
  res.pnote = {rect: rel(pnote, po), texts: texts(pnote, po), icon: icon(pnote, po)};
  const value = [...sec.querySelectorAll('span')].find(s => /4\.69/.test(s.textContent) && !s.children.length);
  res.pvalue = {rect: rel(value, po), texts: texts(value, po)};
  // The plot's note.
  const panel = document.querySelector('[role=tabpanel][aria-labelledby=fx-plot]'), qr = panel.getBoundingClientRect(), qo = [qr.left, qr.top];
  const qnote = [...panel.querySelectorAll('span')].find(s => s.textContent.trim() === 'From the last run, before your edit');
  res.qnote = {rect: rel(qnote, qo), texts: texts(qnote, qo), icon: icon(qnote, qo)};
  // The diagram key's colours.
  const key = document.querySelector('[role=group][aria-label^="Diagram key"]');
  res.key = [...key.querySelectorAll('*')].map(e => { const cs = getComputedStyle(e); return {tag: e.tagName, bg: cs.backgroundColor, stroke: e.getAttribute('stroke'), color: cs.color, text: e.children.length ? '' : e.textContent.trim()}; }).filter(e => e.text || e.stroke || e.bg !== 'rgba(0, 0, 0, 0)');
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


def page(look, work):
    out = work / "Undo"
    subprocess.run(["node", str(RESOLVE), str(CANVAS / "Undo.dc.html"), str(out)], capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    assert "<<MISSING" not in body, look
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>").replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    body, n = re.subn(r'<img src="[^"]*"', f'<img src="{PICTURE}"', body)
    assert n == 1, n
    html = ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>x</title><style>html,body{margin:0;background:#888}</style>"
            + face_css() + "</head><body><div style=\"width:1440px;height:900px;position:relative;overflow:hidden\">" + body + "</div>" + SCRIPT + "</body></html>")
    f = work / f"Undo-{look}.html"
    f.write_text(html, encoding="utf-8")
    return f


def run(html, png, profile):
    base = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", f"--user-data-dir={profile}", "--window-size=1466,993", "--force-device-scale-factor=1",
            "--virtual-time-budget=20000"]
    dom = subprocess.run(base + ["--dump-dom", html.as_uri()], capture_output=True, text=True, timeout=300, encoding="utf-8").stdout
    subprocess.run(base + [f"--screenshot={png}", html.as_uri()], capture_output=True, timeout=300)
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
    (out / "reference").mkdir(exist_ok=True)
    data = {look: run(page(look, work), out / "reference" / f"undo-{look}.png", out / "_profile") for look in LOOKS}
    dest.write_text('"""The Undo mockup (docs/design/mockups/Undo.dc.html) as Chrome lays it out and paints it at 100 %, per look,\n'
                    'measured by undo_measure.py in headless Edge with the fonts the app bundles. Rects are (x, y, w, h);\n'
                    'a text is {text, x, base, w, size, weight, family, color}; colours are Chrome\'s computed strings."""\n\n'
                    '# ruff: noqa: E501\n\nORACLE = ' + pprint.pformat(data, width=110, sort_dicts=False) + "\n", encoding="utf-8")
    print("wrote", dest)
