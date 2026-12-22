# ruff: noqa
"""Measure the U5 parts of the mockups (Main and Diagrams) in headless Edge with the app's
bundled fonts: where each box and text of the results ribbon, the colour legend, the viewport
tools and the stepper strip is, per look, at 100 %. Writes results_mockup.py (the numbers) and
results_reference/<screen>-<look>.png (the page's picture, for the text's ink).

Usage: python -I measure_u5.py OUTDIR   (needs node and Edge; never run by the tests)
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
SCREENS = ("Main", "Diagrams")
FACES = {"Inter": ("Inter", (400, 500, 600, 700)), "IBM Plex Sans": ("IBMPlexSans", (400, 500, 600)),
         "IBM Plex Mono": ("IBMPlexMono", (400, 500, 600)),
         "JetBrains Mono": ("JetBrainsMono", (400, 500, 600))}
NAMES = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}

SCRIPT = r"""
<script>
function rectOf(r, o) { return [r.left - o[0], r.top - o[1], r.width, r.height].map(v => Math.round(v * 100) / 100); }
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
                  role: n.getAttribute('role') || '', rect: rectOf(r, origin), bg: cs.backgroundColor,
                  bgi: cs.backgroundImage === 'none' ? '' : cs.backgroundImage.slice(0, 120),
                  bw: cs.borderTopWidth + ' ' + cs.borderRightWidth + ' ' + cs.borderBottomWidth + ' ' + cs.borderLeftWidth,
                  bc: cs.borderTopColor, color: cs.color, radius: cs.borderTopLeftRadius, op: cs.opacity});
      }
    } else if (n.nodeType === 3 && n.textContent.trim()) {
      const range = document.createRange(); range.selectNodeContents(n);
      const p = n.parentElement, cs = getComputedStyle(p);
      for (const r of range.getClientRects()) {
        out.push({k: 'tx', text: n.textContent.trim(), rect: rectOf(r, origin), size: cs.fontSize,
                  weight: cs.fontWeight, family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(),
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
  const vorigin = [sr.left + bw, sr.top + bw];
  const res = {viewport: [sr.left, sr.top, sr.width, sr.height, bw]};
  const q = s => document.querySelector(s);
  const ribbon = q('[aria-label="Results ribbon"]');
  const rr = ribbon.getBoundingClientRect();
  res.ribbon = measure(ribbon, [rr.left, rr.top]); res.ribbonBox = [rr.left, rr.top, rr.width, rr.height];
  res.legend = [...document.querySelectorAll('[aria-label^="Colour legend"], [aria-label^="Diagram key"]')].map(e => measure(e, vorigin));
  res.legendRect = [...document.querySelectorAll('[aria-label^="Colour legend"], [aria-label^="Diagram key"]')].map(e => rectOf(e.getBoundingClientRect(), vorigin));
  const tools = q('[aria-label="Viewport tools"]');
  res.tools = measure(tools, vorigin);
  const card = q('section[aria-label="Increments and plots"]');
  const cr = card.getBoundingClientRect();
  res.card = [cr.left, cr.top, cr.width, cr.height];
  res.stepper = measure(card, [cr.left, cr.top]);
  const status = q('footer'); const fr = status.getBoundingClientRect();
  res.status = measure(status, [fr.left, fr.top]);
  const pre = document.createElement('pre'); pre.id = 'oracle'; pre.textContent = JSON.stringify(res);
  document.body.appendChild(pre);
  document.title = 'done';
}));
</script>
"""


def face_css():
    rules = []
    for family, (stem, weights) in FACES.items():
        for weight in weights:
            path = FONTS / f"{stem}-{NAMES[weight]}.ttf"
            rules.append(f"@font-face{{font-family:'{family}';font-weight:{weight};"
                         f"src:url('{path.as_uri()}');}}")
    return "<style>" + "".join(rules) + "</style>"


def page(screen, look, work):
    out = work / screen
    r = subprocess.run(["node", str(RESOLVE), str(CANVAS / f"{screen}.dc.html"), str(out)],
                       capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    assert "<<MISSING" not in body, (screen, look)
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>")
    body = body.replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    # No picture of the model under the cards: they are measured over the plain background.
    body = re.sub(r'<img src="[^"]*"', '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" ', body)
    html = ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>x</title>"
            "<style>html,body{margin:0;background:#888}</style>" + face_css() + "</head><body>"
            # A page of exactly the mockups' size, whatever the window is: the layout is the
            # same in the run that measures and the run that takes the picture.
            + '<div style="width:1440px;height:900px;position:relative;overflow:hidden">'
            + body + "</div>" + SCRIPT + "</body></html>")
    f = work / f"{screen}-{look}.html"
    f.write_text(html, encoding="utf-8")
    return f


def run(html, png, profile):
    base = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
            "--no-default-browser-check", "--disable-extensions", f"--user-data-dir={profile}",
            "--window-size=1466,993", "--force-device-scale-factor=1", "--virtual-time-budget=20000"]
    dom = subprocess.run(base + ["--dump-dom", html.as_uri()], capture_output=True, text=True,
                         timeout=120, encoding="utf-8").stdout
    subprocess.run(base + [f"--screenshot={png}", html.as_uri()], capture_output=True, timeout=120)
    m = re.search(r'<pre id="oracle">(.*?)</pre>', dom, re.S)
    import html as h
    return json.loads(h.unescape(m.group(1)))


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1])
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    (out / "reference").mkdir(exist_ok=True)
    data = {}
    for screen in SCREENS:
        for look in LOOKS:
            html = page(screen, look, work)
            data[f"{screen}-{look}"] = run(html, out / "reference" / f"{screen.lower()}-{look}.png",
                                           out / "_profile")
            print(screen, look, {k: len(v) for k, v in data[f"{screen}-{look}"].items()
                                 if isinstance(v, list)})
    (out / "oracle.json").write_text(json.dumps(data), encoding="utf-8")
