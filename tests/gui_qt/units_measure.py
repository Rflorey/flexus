# ruff: noqa
"""Measure the Units page of the Settings mockup (Units.dc.html; U8b holds the app to it) in
headless Edge with the app's bundled fonts: where each box and text of the dialog is, per look,
at 100 %, in three states: the default (SI · kN, m, "Also in the status bar"), the Custom state
(lengths in ft on a set based on SI · kN, m) and the applied state ("Used for this project").
Writes OUTDIR/oracle.json (the numbers, which units_convert.py turns into units_mockup.py) and
OUTDIR/reference/units-<state>-<look>.png (the page's picture, for checking the text's ink).

Usage: python -I units_measure.py OUTDIR FONTDIR   (needs node and Edge; never run by the tests).

The states are made by patching the component's `const st = this.state || {};` in a copy of
the page source before tools/resolve.js resolves it (the page is a small JS class).
"""
import json
import pathlib
import re
import subprocess
import sys

CANVAS = pathlib.Path(r"C:/dev/flexus-planning/ui-design/canvas")  # the design work's page sources
RESOLVE = pathlib.Path(r"C:/dev/flexus-planning/ui-design/tools/resolve.js")
FONTS = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
LOOKS = ("daylight", "drafting", "graphite", "midnight")
FACES = {"Space Grotesk": ("SpaceGrotesk", (400, 500, 600, 700)), "Inter": ("Inter", (400, 500, 600, 700)), "IBM Plex Sans": ("IBMPlexSans", (400, 500, 600)),
         "IBM Plex Mono": ("IBMPlexMono", (400, 500, 600)),
         "JetBrains Mono": ("JetBrainsMono", (400, 500, 600))}
NAMES = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}
STATE_LINE = "const st = this.state || {};"
#: What the page's state is, per measured state.
STATES = {
    "default": "{}",
    "custom": "{ units: { len: 'ft' }, base: 'siKN' }",
    "applied": "{ applied: true }",
}

SCRIPT = r"""
<script>
const R = v => Math.round(v * 1000) / 1000;
const rectOf = (el, o) => { const r = el.getBoundingClientRect(); return [R(r.left - o[0]), R(r.top - o[1]), R(r.width), R(r.height)]; };
const cv = document.createElement('canvas').getContext('2d');
function fontOf(cs) { return `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`; }
function metrics(cs) { cv.font = fontOf(cs); const m = cv.measureText('Hx'); return [m.fontBoundingBoxAscent, m.fontBoundingBoxDescent]; }
function firstText(el) {
  const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) if (n.textContent.trim()) return n;
  return null;
}
// A text's first line: where it starts, its baseline (the line box's top plus the font's ascent), its advance.
function txt(el, o) {
  const n = firstText(el); if (!n) return null;
  const range = document.createRange(); range.selectNodeContents(n);
  const r = range.getClientRects()[0], cs = getComputedStyle(n.parentElement), [a, d] = metrics(cs);
  return {text: n.textContent.trim(), x: R(r.left - o[0]), top: R(r.top - o[1]), base: R(r.top + a - o[1]), w: R(r.width), h: R(r.height),
          asc: a, desc: d, size: cs.fontSize, weight: cs.fontWeight, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(),
          color: cs.color};
}
// A select's shown value: Range cannot reach it, so it is placed as Chrome does (checked against the picture's ink).
function selectValue(sel, o) {
  const cs = getComputedStyle(sel), r = sel.getBoundingClientRect(), [a, d] = metrics(cs);
  const bt = parseFloat(cs.borderTopWidth), bl = parseFloat(cs.borderLeftWidth), bb = parseFloat(cs.borderBottomWidth);
  const pl = parseFloat(cs.paddingLeft), h = r.height - bt - bb;
  const text = sel.selectedOptions[0].textContent;
  const probe = document.createElement('span'); probe.textContent = text;
  probe.style.cssText = 'position:absolute;white-space:nowrap;font:inherit;font-family:' + cs.fontFamily + ';font-size:' + cs.fontSize + ';font-weight:' + cs.fontWeight;
  document.body.appendChild(probe); const w = probe.getBoundingClientRect().width; probe.remove();
  // Its line box is centred in the content box (to a 64th, as Chrome's layout units are) and the half-leading
  // above the glyphs is floored: that puts a value on the same baseline as its row's label.
  const lh = Math.floor(parseFloat(cs.lineHeight) * 64) / 64;
  const top = r.top + bt + Math.floor((h - lh) * 32) / 64 + Math.floor((lh - a - d) / 2);
  return {text, x: R(r.left + bl + pl - o[0]), top: R(top - o[1]), base: R(top + a - o[1]), w: R(w), h: a + d, asc: a, desc: d,
          size: cs.fontSize, weight: cs.fontWeight, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(), color: cs.color};
}
function paint(el) {
  const cs = getComputedStyle(el);
  return {bg: cs.backgroundColor, bgi: cs.backgroundImage === 'none' ? '' : cs.backgroundImage.slice(0, 400), color: cs.color,
          bw: cs.borderTopWidth + ' ' + cs.borderRightWidth + ' ' + cs.borderBottomWidth + ' ' + cs.borderLeftWidth,
          bc: cs.borderTopColor, bcr: cs.borderRightColor, radius: cs.borderTopLeftRadius, op: cs.opacity, shadow: cs.boxShadow,
          weight: cs.fontWeight, size: cs.fontSize, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(), display: cs.display};
}
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const hdr = document.querySelector('header'), dlg = hdr.parentElement, dr = dlg.getBoundingClientRect();
  const o = [dr.left + 1, hdr.getBoundingClientRect().bottom];   // the dialog's client origin
  const B = {}, T = {}, C = {};
  const box = (k, el) => { if (el) B[k] = rectOf(el, o); };
  const text = (k, el) => { const t = el && txt(el, o); if (t) T[k] = t; };
  const spans = [...document.querySelectorAll('span')];
  const nav = document.querySelector('nav'), items = [...nav.querySelectorAll('button')];
  const cur = nav.querySelector('[aria-current=page]');
  box('dialog', dlg); box('nav', nav); box('item', items[0]); box('item.current', cur);
  box('item.icon', items[0].querySelector('svg')); box('item.current.icon', cur.querySelector('svg'));
  text('nav', items[0]); text('nav.current', cur);
  const footer = document.querySelector('footer'), fb = [...footer.querySelectorAll('button')];
  box('footer', footer);
  ['reset', 'ok', 'cancel'].forEach((k, i) => { box(k, fb[i]); text(k, fb[i]); C[k] = paint(fb[i]); });
  const main = document.querySelector('main');
  box('main', main);
  box('heading', main.querySelector('h1')); text('heading', main.querySelector('h1'));
  const intro = main.querySelector('p'); box('intro', intro); text('intro', intro);
  const sys = document.getElementById('fx-system-h'); box('system', sys); text('system', sys);
  const also = spans.find(s => s.textContent === 'Also in the status bar');
  if (also) { box('also', also); text('also', also); C.also = paint(also); }
  const chip = spans.find(s => s.textContent === 'Custom');
  if (chip) {
    box('chip', chip); box('chip.dot', chip.children[0]); text('chip.text', chip);
    const based = spans.find(s => s.textContent.startsWith('based on'));
    box('based', based); text('based', based);
    box('chip.row', chip.parentElement);
    C.chip = paint(chip); C['chip.dot'] = paint(chip.children[0]); C.based = paint(based);
  }
  const grid = document.querySelector('[role=radiogroup]'), cards = [...grid.children];
  box('cards', grid);
  cards.forEach((c, i) => {
    const row = c.children[0], lines = [...c.children[1].children];
    box('card.' + i, c); box('card.' + i + '.radio', row.children[0]);
    box('card.' + i + '.row', row); box('card.' + i + '.samples', c.children[1]);
    text('card.' + i + '.name', row.children[1]);
    if (row.children[2]) { box('card.' + i + '.default', row.children[2]); text('card.' + i + '.default', row.children[2]); }
    lines.forEach((l, j) => { box('card.' + i + '.s' + (j + 1), l); text('card.' + i + '.s' + (j + 1), l); });
    C['card.' + i] = paint(c); C['card.' + i + '.radio'] = paint(row.children[0]);
    C['card.' + i + '.checked'] = c.getAttribute('aria-checked');
  });
  const q = main.querySelectorAll('h2')[1]; box('quantities', q); text('quantities', q);
  const keys = ['len', 'sec', 'area', 'inertia', 'disp', 'rot', 'force', 'moment', 'line', 'stress', 'modulus', 'density'];
  const labels = [...main.querySelectorAll('label')];
  box('qgrid', labels[0].parentElement);
  keys.forEach((k, i) => {
    const l = labels[i], sel = l.querySelector('select');
    box('row.' + k, l); box('label.' + k, l.children[0]); box('select.' + k, sel); box('chevron.' + k, l.querySelector('svg'));
    text('label.' + k, l.children[0]);
    T['value.' + k] = selectValue(sel, o);
    C['select.' + k] = paint(sel); C['chevron.' + k] = paint(l.querySelector('svg'));
  });
  const info = main.lastElementChild;   // the divider, the info icon, the note and the "use" button
  const ir = info.getBoundingClientRect();
  B.rule = [R(ir.left - o[0]), R(ir.top - o[1]), R(ir.width), 1]; box('info.row', info); C.rule = paint(info);
  box('info', info.children[0]); C.info = paint(info.children[0]);
  box('title', info.children[1].children[0]); text('title', info.children[1].children[0]);
  box('note', info.children[1].children[1]); text('note', info.children[1].children[1]);
  const use = info.querySelector('button'); box('use', use); text('use', use); C.use = paint(use);
  const check = use.querySelector('svg');
  if (check && check.getBoundingClientRect().width > 0) { box('use.check', check); C['use.check'] = paint(check); }
  C.dialog = paint(dlg); C.header = paint(hdr); C.nav = paint(nav); C.footer = paint(footer);
  C.item = paint(items[0]); C['item.current'] = paint(cur); C['item.icon'] = paint(items[0].querySelector('svg')); C['item.current.icon'] = paint(cur.querySelector('svg'));
  C.heading = paint(main.querySelector('h1')); C.intro = paint(intro); C.system = paint(sys); C.quantities = paint(q);
  C['label.len'] = paint(labels[0].children[0]);
  const pre = document.createElement('pre'); pre.id = 'oracle'; pre.textContent = JSON.stringify({boxes: B, texts: T, paints: C});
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
            rules.append(f"@font-face{{font-family:'{family}';font-weight:{weight};"
                         f"src:url('{path.as_uri()}');}}")
    return "<style>" + "".join(rules) + "</style>"


def page(state, look, work):
    source = (CANVAS / "Units.dc.html").read_text(encoding="utf-8")
    assert source.count(STATE_LINE) == 1
    patched = work / f"Units-{state}.dc.html"
    patched.write_text(source.replace(STATE_LINE, f"const st = {STATES[state]};"), encoding="utf-8")
    out = work / f"Units-{state}"
    subprocess.run(["node", str(RESOLVE), str(patched), str(out)], capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    assert "<<MISSING" not in body, (state, look)
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>")
    body = body.replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    html = ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>x</title>"
            "<style>html,body{margin:0;background:#888}</style>" + face_css() + "</head><body>"
            + '<div style="width:1440px;height:900px;position:relative;overflow:hidden">'
            + body + "</div>" + SCRIPT + "</body></html>")
    f = work / f"Units-{state}-{look}.html"
    f.write_text(html, encoding="utf-8")
    return f


def run(html, png, profile):
    base = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
            "--no-default-browser-check", "--disable-extensions", f"--user-data-dir={profile}",
            "--window-size=1466,993", "--force-device-scale-factor=1", "--virtual-time-budget=20000"]
    dom = subprocess.run(base + ["--dump-dom", html.as_uri()], capture_output=True, text=True,
                         timeout=300, encoding="utf-8").stdout
    if png is not None:
        subprocess.run(base + [f"--screenshot={png}", html.as_uri()], capture_output=True, timeout=300)
    m = re.search(r'<pre id="oracle">(.*?)</pre>', dom, re.S)
    import html as h
    return json.loads(h.unescape(m.group(1)))


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1])
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    (out / "reference").mkdir(exist_ok=True)
    data = {}
    for state in STATES:
        for look in LOOKS:
            html = page(state, look, work)
            data[f"{state}-{look}"] = run(html, out / "reference" / f"units-{state}-{look}.png",
                                          out / "_profile")
            print(state, look, {k: len(v) for k, v in data[f"{state}-{look}"].items()})
    (out / "oracle.json").write_text(json.dumps(data), encoding="utf-8")
