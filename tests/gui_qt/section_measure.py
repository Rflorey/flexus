# ruff: noqa
"""Measure the section boards (Section, SectionShape and Solid .dc.html in docs/design/mockups) in headless
Edge with the app's bundled fonts, per look at 100 %, as agent_measure.py does, whose pages and measuring
this uses: for the parts test_section_look.py holds the app to, the box, the paint, the words and the icons.
The dialog's parts are measured from the dialog's own box, Properties' from its card's.

Usage: python -I section_measure.py OUTDIR FONTDIR DEST   (needs node and Edge; never run by the tests).
Writes DEST (tests/gui_qt/section_mockup.py). All paths absolute. OUTDIR gets the pages and Edge's
profile: keep it out of the repository.
"""
import pathlib
import pprint
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import agent_measure as measure

MIDDLE = "[role=dialog] > div > div:nth-child(2)"
MAIN = "[role=dialog] main"
COMMON = {
    "header": ("[role=dialog] > header", "one"), "nav": ("[role=dialog] nav", "one"),
    "items": ("nav button", "all"), "navrule": ("nav li[aria-hidden]", "one"),
    "middle": (MIDDLE, "one"), "svg": (MAIN + " > div:first-child > svg", "one"),
    "headrow": (MAIN + " > div:nth-child(2)", "one"), "head": (MAIN + " h2", "one"),
    "drawingin": (MAIN + " > div:nth-child(2) > span", "one"),
    "columns": (MAIN + " > div:nth-child(3) > div", "all"),
    "rows": (MAIN + " > div:nth-child(3) > div > div", "all"),
    "notes": (MAIN + " > div:nth-child(4) > p", "all"),
    "footer": ("[role=dialog] > footer", "one"), "buttons": ("[role=dialog] > footer > button", "all"),
    "name": (MIDDLE + " > div:last-child input", "one"),
    "namelabel": (MIDDLE + " > div:last-child label > span", "one"),
}
measure.PARTS = {
    "Section": ((1000, 700), "[role=dialog]", {
        **COMMON, "segmented": ("[role=radiogroup]", "one"), "segments": ("[role=radio]", "all"),
        "familylabel": (MIDDLE + " > label > span", "one"), "family": (MIDDLE + " select", "one"),
        "search": (MIDDLE + " input[type=search]", "one"), "list": ("[role=listbox]", "one"),
        "options": ("[role=option]", "all"),
    }),
    "SectionShape": ((1000, 700), "[role=dialog]", {
        **COMMON, "dimhead": (MIDDLE + " > h2", "one"), "labels": (MIDDLE + " > label > span:first-child", "all"),
        "fields": (MIDDLE + " > label > input", "all"), "units": (MIDDLE + " > label > span:last-child", "all"),
        "note": (MIDDLE + " > p", "one"),
    }),
    "Solid": ((1440, 900), "aside", {
        "rule": ("aside > div[style*='height:1px']:last-of-type", "one"),
        "section": ("aside > section:last-child", "one"), "head": ("aside > section:last-child > h3", "one"),
        "svg": ("aside > section:last-child > div > svg", "one"),
        "name": ("aside > section:last-child > div > div > div:first-child", "one"),
        "rows": ("aside > section:last-child > div > div > div:not(:first-child)", "all"),
        "button": ("aside > section:last-child > button", "one"),
    }),
}

if __name__ == "__main__":
    out, dest = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[3])
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    data = {screen: {look: measure.run(*measure.page(screen, look, work), out / "_profile")
                     for look in measure.LOOKS} for screen in measure.PARTS}
    dest.write_text('"""The section boards (Section, SectionShape and Solid .dc.html in docs/design/mockups) as Chrome\n'
                    'lays them out and paints them at 100 %, per look, measured by section_measure.py. Rects are\n'
                    '(x, y, w, h), the dialog\'s from its box and Properties\' from its card\'s; a text is\n'
                    '{text, x, base, w, size, weight, family, color}; colours are Chrome\'s computed strings."""\n\n'
                    '# ruff: noqa: E501\n\nORACLE = ' + pprint.pformat(data, width=110, sort_dicts=False) + "\n",
                    encoding="utf-8", newline="\n")
    print("wrote", dest)
