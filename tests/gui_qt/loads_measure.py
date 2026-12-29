# ruff: noqa
"""Measure the boards of the Generate combinations dialog and of Study settings' loads (Generate, GenerateAisc
and StudyLoads .dc.html in docs/design/mockups) in headless Edge with the app's bundled fonts, per look at
100 %, as agent_measure.py does, whose pages and measuring this uses: for the parts test_generate_look.py
holds the app to, the box, the paint, the words and the icons. Each dialog's parts are measured from its box.

Usage: python -I loads_measure.py OUTDIR FONTDIR DEST   (needs node and Edge; never run by the tests).
Writes DEST (tests/gui_qt/loads_mockup.py). All paths absolute. OUTDIR gets the pages and Edge's profile:
keep it out of the repository.
"""
import pathlib
import pprint
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import agent_measure as measure

DIALOG = "[role=dialog]"
MIDDLE = DIALOG + " > div > div:nth-child(2)"
CASES = 'section[aria-label="Load cases"]'
OPTIONS = MIDDLE + " > section:not([aria-label='Load cases'])"
FOOT = {"footer": (DIALOG + " > footer", "one"), "buttons": (DIALOG + " > footer > button", "all")}
GENERATE = {
    **FOOT, "footnote": (DIALOG + " > footer > span", "one"), "items": ("nav button", "all"),
    "heads": (MIDDLE + " h2", "all"), "names": (CASES + " > div > div:first-child > span:first-child", "all"),
    "lists": (CASES + " select", "all"), "letters": (CASES + " > div > div:first-child > span:last-child", "all"),
    "psi": (CASES + " span:has(> sub)", "all"),
    "checks": (OPTIONS + " label", "all"), "boxes": (OPTIONS + " label > span[aria-hidden]", "all"),
    "note": (MIDDLE + " > p", "one"), "count": ("main h2", "one"), "groups": ("main h3", "all"),
    "rows": ("main li > label", "all"), "rowboxes": ("main li > label > span[aria-hidden]", "all"),
}
measure.PARTS = {
    "Generate": ((1000, 700), DIALOG, GENERATE),
    "GenerateAisc": ((1000, 700), DIALOG, GENERATE),
    "StudyLoads": ((440, 500), DIALOG, {
        **FOOT, "intro": ("main > p", "one"), "heads": ("main h2", "all"),
        "loads": ("[role=radiogroup] > span", "one"), "choices": ("[role=radiogroup] label", "all"),
        "radios": ("[role=radiogroup] label > span[aria-hidden]", "all"), "lists": ("main select", "all"),
        "about": ("main > section > p", "all"), "elements": ("main > section > label > span", "one"),
        "field": ("main input[type=text]", "one"), "check": ("main > section:last-child label", "one"),
        "box": ("main > section:last-child label > span[aria-hidden]", "one"),
    }),
}

if __name__ == "__main__":
    out, dest = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[3])
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    data = {screen: {look: measure.run(*measure.page(screen, look, work), out / "_profile")
                     for look in measure.LOOKS} for screen in measure.PARTS}
    dest.write_text('"""The boards Generate, GenerateAisc and StudyLoads (.dc.html in docs/design/mockups) as Chrome lays\n'
                    'them out and paints them at 100 %, per look, measured by loads_measure.py. Rects are (x, y, w, h)\n'
                    'from the dialog\'s box; a text is {text, x, base, w, size, weight, family, color}; colours are\n'
                    'Chrome\'s computed strings."""\n\n'
                    '# ruff: noqa: E501\n\nORACLE = ' + pprint.pformat(data, width=110, sort_dicts=False) + "\n",
                    encoding="utf-8", newline="\n")
    print("wrote", dest)
