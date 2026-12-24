# ruff: noqa
"""Measure the Tables mockup (Tables.dc.html; U9 holds the app to it) in headless Edge with the
app's bundled fonts, per look, at 100 % on a 1440 by 900 page: the Model ribbon's Tables
button, the Members table's strip, headings, rows (the selected one, a plain one, the muted
worked-out cell, tick boxes), the refused cell with its danger ring and chip, the last line,
the status bar's table item and the Browser's highlighted row. Writes OUTDIR/oracle.json (the
numbers, which tables_convert.py turns into tables_mockup.py) and
OUTDIR/reference/tables-<look>.png.

Usage: python -I tables_measure.py OUTDIR FONTDIR   (needs node and Edge; never run by the
tests). Both paths must be absolute. 
The page's picture is a blob URL that does not load here: it is replaced by a transparent SVG of
the picture's own 1800 by 1100 shape, so the view lays out as it does with the picture.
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
PICTURE = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1800' height='1100'%3E%3C/svg%3E"

SCRIPT = r"""
<script>
const R = v => Math.round(v * 1000) / 1000;
const rel = (el, o) => { const r = el.getBoundingClientRect(); return [R(r.left - o[0]), R(r.top - o[1]), R(r.width), R(r.height)]; };
const cv = document.createElement('canvas').getContext('2d');
function metrics(cs) { cv.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`; const m = cv.measureText('Hx'); return [m.fontBoundingBoxAscent, m.fontBoundingBoxDescent]; }
// Every text of an element, in order: where it starts, its baseline (the line box's top plus the font's ascent), its advance.
function texts(el, o) {
  const out = [], w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) {
    if (!n.textContent.trim()) continue;
    const range = document.createRange(); range.selectNodeContents(n);
    const r = range.getClientRects()[0], cs = getComputedStyle(n.parentElement), [a, d] = metrics(cs);
    out.push({text: n.textContent.replace(/\s+/g, ' '), x: R(r.left - o[0]), top: R(r.top - o[1]), base: R(r.top + a - o[1]), w: R(r.width), h: R(r.height),
              asc: a, desc: d, size: cs.fontSize, weight: cs.fontWeight, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(),
              color: cs.color, spacing: cs.letterSpacing, transform: cs.textTransform, caps: cs.fontVariantCaps});
  }
  return out;
}
function paint(el) {
  const cs = getComputedStyle(el);
  return {bg: cs.backgroundColor, color: cs.color,
          bw: cs.borderTopWidth + ' ' + cs.borderRightWidth + ' ' + cs.borderBottomWidth + ' ' + cs.borderLeftWidth,
          bc: cs.borderTopColor, bcb: cs.borderBottomColor, radius: cs.borderTopLeftRadius, op: cs.opacity, shadow: cs.boxShadow,
          weight: cs.fontWeight, size: cs.fontSize, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(),
          pad: cs.paddingTop + ' ' + cs.paddingRight + ' ' + cs.paddingBottom + ' ' + cs.paddingLeft};
}
function icon(el, o) { const s = el.querySelector('svg'); return s ? {rect: rel(s, o), color: getComputedStyle(s).color} : null; }
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const res = {}, W = [0, 0];
  // The Model ribbon's Tables button, from the ribbon's top left.
  const ribbon = document.querySelector('[aria-label="Model ribbon"]'), rr = ribbon.getBoundingClientRect(), ro = [rr.left, rr.top];
  res.ribbon = {box: rel(ribbon, W), paint: paint(ribbon), groups: [], buttons: []};
  [...ribbon.querySelectorAll('[role=group]')].forEach(g => {
    const label = [...g.children].find(c => c.tagName === 'SPAN');
    res.ribbon.groups.push({aria: g.getAttribute('aria-label'), rect: rel(g, ro), label: texts(label, ro)[0], labelRect: rel(label, ro)});
    [...g.querySelectorAll('button')].forEach(b => {
      const svgs = b.querySelectorAll('svg');
      res.ribbon.buttons.push({group: g.getAttribute('aria-label'), rect: rel(b, ro), paint: paint(b), texts: texts(b, ro),
                               icon: rel(svgs[0], ro), iconColor: getComputedStyle(svgs[0]).color,
                               chevron: svgs.length > 1 ? rel(svgs[1], ro) : null, title: b.getAttribute('title')});
    });
  });
  // The table's panel, from its top left.
  const panel = document.querySelector('[role=tabpanel][aria-labelledby=fx-members]'), pr = panel.getBoundingClientRect(), po = [pr.left, pr.top];
  res.panel = {rect: rel(panel, W), paint: paint(panel)};
  const kids = [...panel.children], strip = kids[0], grid = kids[1], foot = kids[2];
  res.strip = {rect: rel(strip, po), paint: paint(strip)};
  const sk = [...strip.children];
  res.count = {rect: rel(sk[0], po), texts: texts(sk[0], po)};
  res.info = {rect: rel(sk[1], po), paint: paint(sk[1]), icon: icon(sk[1], po), tip: sk[1].getAttribute('title')};
  const input = sk[2].querySelector('input'), holder = [...sk[2].querySelectorAll('span')].find(s => /Filter/.test(s.textContent));
  res.filter = {rect: rel(sk[2], po), input: rel(input, po), paint: paint(input), icon: icon(sk[2], po), placeholder: texts(holder, po)[0]};
  res.buttons = [...sk[3].querySelectorAll('button')].map(b => ({rect: rel(b, po), paint: paint(b), icon: icon(b, po), texts: texts(b, po), title: b.getAttribute('title')}));
  // The headings.
  const table = grid.querySelector('table');
  res.table = {rect: rel(table, po), grid: rel(grid, po), scroller: rel(grid.firstElementChild, po)};
  res.heads = [...table.querySelectorAll('thead th')].map(th => {
    const span = th.firstElementChild;
    return {rect: rel(th, po), span: rel(span, po), paint: paint(span), texts: texts(span, po), align: getComputedStyle(th).textAlign,
            calc: (span.querySelector('svg') ? {rect: rel(span.querySelector('svg'), po), color: getComputedStyle(span.querySelector('svg')).color} : null)};
  });
  res.headRow = rel(table.querySelector('thead tr'), po);
  // The rows.
  res.rows = [...table.querySelectorAll('tbody tr')].map(tr => ({
    index: tr.getAttribute('aria-rowindex'), selected: tr.getAttribute('aria-selected'), rect: rel(tr, po),
    cells: [...tr.children].map(td => {
      const span = td.firstElementChild, e = {rect: rel(td, po), span: rel(span, po), paint: paint(span), texts: texts(span, po)};
      const svg = span.querySelector(':scope > svg'); if (svg) e.chevron = {rect: rel(svg, po), color: getComputedStyle(svg).color};
      const box = span.querySelector('input[type=checkbox]'); if (box) e.tick = {rect: rel(box, po), paint: paint(box)};
      const inp = td.querySelector('input[type=text]'); if (inp) {
        e.edit = {rect: rel(inp, po), paint: paint(inp), value: inp.value, chevron: icon(td.firstElementChild, po)};
      }
      return e;
    })}));
  // The refused cell's chip.
  const chip = document.getElementById('fx-cell-error');
  res.chip = {rect: rel(chip, po), paint: paint(chip), texts: texts(chip, po), icon: icon(chip, po)};
  res.scroll = {rect: rel(grid.querySelector('span[aria-hidden]'), po), thumb: rel(grid.querySelector('span[aria-hidden] span'), po), paint: paint(grid.querySelector('span[aria-hidden] span'))};
  // The last line.
  res.foot = {rect: rel(foot, po), paint: paint(foot), icon: icon(foot, po), texts: texts(foot, po)};
  // The status bar's table item, from the footer.
  const footer = document.querySelector('footer'), fr = footer.getBoundingClientRect(), fo = [fr.left, fr.top];
  const item = [...footer.querySelectorAll('span')].find(s => /Members: \d+ rows/.test(s.textContent) && s.querySelector('svg'));
  const selected = [...footer.querySelectorAll('span')].find(s => /member selected/.test(s.textContent) && s.querySelector('svg'));
  res.status = {footer: rel(footer, W), selected: rel(selected, fo), item: rel(item, fo), itemInWindow: rel(item, W), icon: icon(item, fo), texts: texts(item, fo), paint: paint(item)};
  // The Browser's highlighted row, from the Browser's top left.
  const nav = document.querySelector('nav[aria-label="Browser"]'), nr = nav.getBoundingClientRect(), no = [nr.left, nr.top];
  const hot = nav.querySelector('button[aria-current=true]');
  res.browser = {rect: rel(hot, no), paint: paint(hot), texts: texts(hot, no), icons: [...hot.querySelectorAll('svg')].map(s => ({rect: rel(s, no), color: getComputedStyle(s).color})),
                 title: hot.getAttribute('title'), nav: rel(nav, W)};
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
            rules.append(f"@font-face{{font-family:'{family}';font-weight:{weight};"
                         f"src:url('{path.as_uri()}');}}")
    return "<style>" + "".join(rules) + "</style>"


def page(look, work):
    out = work / "Tables"
    subprocess.run(["node", str(RESOLVE), str(CANVAS / "Tables.dc.html"), str(out)],
                   capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    assert "<<MISSING" not in body, look
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>")
    body = body.replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    body, n = re.subn(r'<img src="[^"]*"', f'<img src="{PICTURE}"', body)
    assert n == 1, n
    html = ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>x</title>"
            "<style>html,body{margin:0;background:#888}</style>" + face_css() + "</head><body>"
            + '<div style="width:1440px;height:900px;position:relative;overflow:hidden">'
            + body + "</div>" + SCRIPT + "</body></html>")
    f = work / f"Tables-{look}.html"
    f.write_text(html, encoding="utf-8")
    return f


def run(html, png, profile):
    base = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
            "--no-default-browser-check", "--disable-extensions", f"--user-data-dir={profile}",
            "--window-size=1466,993", "--force-device-scale-factor=1", "--virtual-time-budget=20000"]
    dom = subprocess.run(base + ["--dump-dom", html.as_uri()], capture_output=True, text=True,
                         timeout=300, encoding="utf-8").stdout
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
    for look in LOOKS:
        data[look] = run(page(look, work), out / "reference" / f"tables-{look}.png", out / "_profile")
        print(look, list(data[look]))
    (out / "oracle.json").write_text(json.dumps(data), encoding="utf-8")
