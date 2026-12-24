# ruff: noqa
"""Measure the new parts of the Dimensions mockup (Dimensions.dc.html; U8b holds the app to it) in
headless Edge with the app's bundled fonts, per look, at 100 % on a 1440 by 900 page: the View
ribbon (with its new Show group), the status bar's units button with its menu open, the scale bar
in the 3D viewport and the dimension chips on the picture. Writes OUTDIR/oracle.json (the numbers,
which dimensions_convert.py turns into dimensions_mockup.py) and OUTDIR/reference/dimensions-<look>.png.

Usage: python -I dimensions_measure.py OUTDIR FONTDIR   (needs node and Edge; never run by the
tests). Both paths must be absolute.

The page's picture is a blob URL that does not load here: it is replaced by a transparent SVG of
the picture's own 1800 by 1100 shape, so the overlay lays out as it does with the picture.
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
          color: cs.color, spacing: cs.letterSpacing, transform: cs.textTransform, caps: cs.fontVariantCaps};
}
function paint(el) {
  const cs = getComputedStyle(el);
  return {bg: cs.backgroundColor, bgi: cs.backgroundImage === 'none' ? '' : cs.backgroundImage.slice(0, 400), color: cs.color,
          bw: cs.borderTopWidth + ' ' + cs.borderRightWidth + ' ' + cs.borderBottomWidth + ' ' + cs.borderLeftWidth,
          bc: cs.borderTopColor, radius: cs.borderTopLeftRadius, op: cs.opacity, shadow: cs.boxShadow, transform: cs.transform,
          weight: cs.fontWeight, size: cs.fontSize, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(),
          pad: cs.paddingTop + ' ' + cs.paddingRight + ' ' + cs.paddingBottom + ' ' + cs.paddingLeft, fill: cs.fill};
}
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const res = {};
  // The View ribbon, from its own top left.
  const ribbon = document.querySelector('[aria-label="View ribbon"]'), ro = [ribbon.getBoundingClientRect().left, ribbon.getBoundingClientRect().top];
  res.ribbon = {box: rel(ribbon, [0, 0]), paint: paint(ribbon), groups: [], rules: [], buttons: []};
  [...ribbon.querySelectorAll('[role=group]')].forEach(g => {
    const label = [...g.children].find(c => c.tagName === 'SPAN');
    res.ribbon.groups.push({aria: g.getAttribute('aria-label'), rect: rel(g, ro), label: txt(label, ro), labelRect: rel(label, ro), labelPaint: paint(label), row: rel(g.children[0], ro)});
    [...g.querySelectorAll('button')].forEach(b => {
      const svg = b.querySelector('svg');
      res.ribbon.buttons.push({group: g.getAttribute('aria-label'), pressed: b.getAttribute('aria-pressed'), rect: rel(b, ro), paint: paint(b),
                               label: txt(b, ro), icon: rel(svg, ro), iconPaint: paint(svg), n: res.ribbon.buttons.length});
    });
  });
  [...ribbon.children].filter(e => e.tagName === 'SPAN' && e.getBoundingClientRect().width === 1).forEach(e => res.ribbon.rules.push({rect: rel(e, ro), paint: paint(e)}));
  const collapse = ribbon.querySelector('[aria-label="Collapse ribbon"]');
  res.ribbon.collapse = {rect: rel(collapse, ro), paint: paint(collapse), icon: rel(collapse.querySelector('svg'), ro)};
  // The status bar's units button and its open menu.
  const footer = document.querySelector('footer'), fo = [footer.getBoundingClientRect().left, footer.getBoundingClientRect().top];
  const ub = footer.querySelector('[aria-haspopup=menu]'), bo = [ub.getBoundingClientRect().left, ub.getBoundingClientRect().top];
  res.status = {footer: rel(footer, [0, 0]), footerPaint: paint(footer), button: rel(ub, [0, 0]), buttonInFooter: rel(ub, fo), buttonPaint: paint(ub),
                label: txt(ub, bo), icon: rel(ub.querySelector('svg'), bo), iconPaint: paint(ub.querySelector('svg')), aria: ub.getAttribute('aria-label')};
  const menu = document.querySelector('[role=menu][aria-label=Units]'), mo = [menu.getBoundingClientRect().left, menu.getBoundingClientRect().top];
  res.menu = {rect: rel(menu, bo), window: rel(menu, [0, 0]), paint: paint(menu), rows: []};
  [...menu.children].forEach(c => {
    const e = {role: c.getAttribute('role') || '', rect: rel(c, mo), paint: paint(c), checked: c.getAttribute('aria-checked')};
    if (c.tagName === 'BUTTON') {
      const svg = c.querySelector('svg');
      e.label = txt(c, mo);
      if (svg) { e.check = rel(svg, mo); e.checkPaint = paint(svg); } else { e.blank = rel(c.querySelector('span[aria-hidden]'), mo); }
      const sh = [...c.children].filter(k => k.tagName === 'SPAN' && !k.hasAttribute('aria-hidden'))[0];
      if (sh) { e.short = txt(sh, mo); e.shortRect = rel(sh, mo); e.shortPaint = paint(sh); }
    }
    res.menu.rows.push(e);
  });
  // The scale bar, from the 3D viewport's bottom left (y is negative above it).
  const sec = document.querySelector('[aria-label="3D viewport"]'), sr = sec.getBoundingClientRect(), bl = [sr.left, sr.bottom];
  res.viewport = {rect: rel(sec, [0, 0]), paint: paint(sec)};
  const pic = sec.querySelector('img').parentElement;
  res.picture = {rect: rel(pic, [sr.left, sr.top]), size: rel(pic, [0, 0])};
  const sb = sec.querySelector('[role=img][aria-label^="Scale bar:"]'), kids = [...sb.children];
  res.scale = {aria: sb.getAttribute('aria-label'), rect: rel(sb, bl), bar: rel(kids[0], bl), barPaint: paint(kids[0]),
               segments: [...kids[0].children].map(s => ({rect: rel(s, bl), bg: getComputedStyle(s).backgroundColor})),
               zero: {rect: rel(kids[1], bl), paint: paint(kids[1]), text: txt(kids[1], bl)},
               end: {rect: rel(kids[2], bl), paint: paint(kids[2]), text: txt(kids[2], bl)}};
  // The dimension chips, from each one's anchor: the point at left/top (in %) of the picture.
  res.chips = [...pic.querySelectorAll('span')].filter(s => /^\d+\.\d\d m$/.test(s.textContent)).map(s => {
    const pr = pic.getBoundingClientRect();
    const a = [pr.left + parseFloat(s.style.left) * pr.width / 100, pr.top + parseFloat(s.style.top) * pr.height / 100];
    return {text: s.textContent, left: s.style.left, top: s.style.top, transform: s.style.transform, anchor: [R(a[0] - pr.left), R(a[1] - pr.top)],
            rect: rel(s, a), paint: paint(s), label: txt(s, a)};
  });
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
    out = work / "Dimensions"
    subprocess.run(["node", str(RESOLVE), str(CANVAS / "Dimensions.dc.html"), str(out)],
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
    f = work / f"Dimensions-{look}.html"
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
        data[look] = run(page(look, work), out / "reference" / f"dimensions-{look}.png", out / "_profile")
        print(look, list(data[look]))
    (out / "oracle.json").write_text(json.dumps(data), encoding="utf-8")
