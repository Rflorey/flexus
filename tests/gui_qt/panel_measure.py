# ruff: noqa
"""Measure U6's parts of the mockups (the bottom panel's tab strip and Plot tab of Diagrams, the
status bar's warning item of Diagrams and Main) in headless Edge with the app's bundled fonts, per
look, at 100 %. Reuses results_measure's page and run. Writes OUTDIR/panel.json and
OUTDIR/reference/<screen>-<look>-panel.png (the bottom card's picture, for the text's ink); then
panel_convert.py makes tests/gui_qt/panel_mockup.py of them.

Usage: python -I panel_measure.py OUTDIR FONTDIR   (needs node and Edge; never run by the tests).
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import results_measure as base  # noqa: E402  (takes FONTS from argv[2])

SCRIPT = base.SCRIPT.split("window.addEventListener")[0] + r"""
window.addEventListener('load', () => document.fonts.ready.then(() => {
  const q = s => document.querySelector(s);
  const res = {};
  const card = q('section[aria-label="Increments and plots"]');
  const cr = card.getBoundingClientRect();
  res.card = [cr.left, cr.top, cr.width, cr.height];
  const origin = [cr.left, cr.top];
  const tabs = q('[aria-label="Bottom panel"]');
  const strip = tabs.parentElement;
  const sr = strip.getBoundingClientRect();
  res.strip = measure(strip, origin);
  res.stripRect = rectOf(sr, origin);
  const panel = q('[role="tabpanel"]');
  const pr = panel.getBoundingClientRect();
  res.panel = measure(panel, origin);
  res.panelRect = rectOf(pr, origin);
  const svg = panel.querySelector('svg[role="img"]');
  const svr = svg.getBoundingClientRect();
  res.svgRect = rectOf(svr, origin);
  // The svg's own parts, in the svg's user units from its top left: lines, texts, circles, rects.
  const k = svr.width / 820;
  res.svgScale = [svr.width, svr.height, svr.width / 820, svr.height / 150];
  res.svgParts = [...svg.querySelectorAll('text, circle, rect:not([width="752"])')].map(e => {
    const r = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    return {tag: e.tagName.toLowerCase(), text: e.textContent, rect: rectOf(r, [svr.left, svr.top]),
            fill: cs.fill, stroke: cs.stroke, size: cs.fontSize, weight: cs.fontWeight,
            family: cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim(),
            attrs: ['cx','cy','r','x','y','width','height','rx'].map(a => e.getAttribute(a))};
  });
  const status = q('footer'); const fr = status.getBoundingClientRect();
  res.status = measure(status, [fr.left, fr.top]);
  res.statusRect = [fr.left, fr.top, fr.width, fr.height];
  res.warn = rectOf(q('footer a[href="#fx-problems"]').getBoundingClientRect(), [fr.left, fr.top]);
  const pre = document.createElement('pre'); pre.id = 'oracle'; pre.textContent = JSON.stringify(res);
  document.body.appendChild(pre);
  document.title = 'done';
}));
</script>
"""

if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1])
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    (out / "reference").mkdir(exist_ok=True)
    base.SCRIPT = SCRIPT
    data = {}
    for screen in ("Diagrams", "Main"):
        for look in base.LOOKS:
            html = base.page(screen, look, work)
            data[f"{screen}-{look}"] = base.run(
                html, out / "reference" / f"{screen.lower()}-{look}-panel.png", out / "_profile")
            print(screen, look)
    (out / "panel.json").write_text(json.dumps(data), encoding="utf-8")
