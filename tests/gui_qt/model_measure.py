# ruff: noqa
"""Measure the Model ribbon of the Multibody mockup (U8 holds the Geometry, Model and Loads ribbons to it) in headless Edge with the app's bundled fonts:
where each box, text and icon of the Model ribbon is (and each of its groups and the rules
between them), per look, at 100 %. Writes OUTDIR/oracle.json (the numbers, which
model_convert.py turns into model_mockup.py) and OUTDIR/reference/multibody-<look>.png
(the page's picture, for the ribbon's ink).

Usage: python -I model_measure.py OUTDIR FONTDIR   (needs node and Edge; never run by the
tests).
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
SCREENS = ("Multibody",)
FACES = {"Space Grotesk": ("SpaceGrotesk", (400, 500, 600, 700)), "Inter": ("Inter", (400, 500, 600, 700)), "IBM Plex Sans": ("IBMPlexSans", (400, 500, 600)),
         "IBM Plex Mono": ("IBMPlexMono", (400, 500, 600)),
         "JetBrains Mono": ("JetBrainsMono", (400, 500, 600))}
NAMES = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}
#: A transparent 1 by 1 px PNG.
PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGBgAAAABQABpfZFQAAAAABJRU5ErkJggg=="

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
                  bc: cs.borderTopColor, color: cs.color, radius: cs.borderTopLeftRadius, op: cs.opacity,
                  fill: cs.fill, stroke: cs.stroke});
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
  const ribbon = document.querySelector('[aria-label="Model ribbon"]');
  const rr = ribbon.getBoundingClientRect(), o = [rr.left, rr.top];
  const res = {};
  res.ribbon = measure(ribbon, o); res.ribbonBox = [rr.left, rr.top, rr.width, rr.height];
  res.groups = [...ribbon.querySelectorAll('[role=group]')].map(e => ({aria: e.getAttribute('aria-label') || '', rect: rectOf(e.getBoundingClientRect(), o)}));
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


def page(screen, look, work):
    out = work / screen
    subprocess.run(["node", str(RESOLVE), str(CANVAS / f"{screen}.dc.html"), str(out)],
                   capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    assert "<<MISSING" not in body, (screen, look)
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>")
    body = body.replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    # No picture of the model under the ribbon.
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
