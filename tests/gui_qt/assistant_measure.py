# ruff: noqa
"""Measure A4's mockups (Assistant, AssistantBudget, AssistantStart and AssistantSettings .dc.html in
docs/design/mockups) in headless Edge with the app's bundled fonts, per look at 100 %, as agent_measure.py
does, whose pages and measuring this uses: for the parts test_assistant_look.py holds the app to, the box,
the paint, the words and the icons. The panel's parts are measured from the right card's own box.

Usage: python -I assistant_measure.py OUTDIR FONTDIR DEST   (needs node and Edge; never run by the tests).
Writes DEST (tests/gui_qt/assistant_mockup.py). All paths absolute. OUTDIR gets the pages and Edge's
profile: keep it out of the repository.
"""
import pathlib
import pprint
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import agent_measure as measure

CONVERSATION = "#fx-conversation"
CARD = {"card": ("aside [role=group]", "one"), "cardtitle": ("#fx-card-title", "one"),
        "cardtext": ("aside [role=group] > p", "one"), "cardbuttons": ("aside [role=group] button", "all")}
COMPOSER = {"composer": (CONVERSATION + " + div", "one"), "textarea": ("aside textarea", "one"),
            "attach": ("aside [aria-label='Attach files']", "one"), "stop": ("aside [aria-label=Stop]", "one"),
            "foot": (CONVERSATION + " + div > div:last-child > span", "all")}
measure.PARTS = {
    "Assistant": ((1440, 900), "aside", {
        "tabs": ("aside [role=tab]", "all"),
        "buttons": ("aside [aria-label='New conversation'], aside [aria-label=More]", "all"),
        "labels": (CONVERSATION + " h3:not(#fx-card-title)", "all"),
        "bubble": (CONVERSATION + " > div:first-child > div", "one"),
        "bubbletext": (CONVERSATION + " > div:first-child > div > p", "one"),
        "chips": (CONVERSATION + " > div:first-child > div > div > span", "all"),
        "claude": (CONVERSATION + " > div:not([role=group]) > p", "all"),
        "links": (CONVERSATION + " a", "all"), "steps": (CONVERSATION + " ul", "one"),
        "rows": (CONVERSATION + " li", "all"), "undos": (CONVERSATION + " li button", "all"),
        **CARD, **COMPOSER,
    }),
    "AssistantBudget": ((1440, 900), "aside", {**CARD, "icon": ("aside [role=group] svg", "one"), **COMPOSER}),
    "AssistantStart": ((1440, 900), "aside", {
        "tile": ("aside [role=tabpanel] > span", "one"), "heading": ("aside [role=tabpanel] > h3", "one"),
        "paragraphs": ("aside [role=tabpanel] > p", "all"), "buttons": ("aside [role=tabpanel] button", "all"),
        "link": ("#fx-desktop", "one"), "dialog": ("[role=dialog]", "one"),
        "field": ("[role=dialog] > div > div", "one"),
        "words": ("[role=dialog] > div > label, [role=dialog] > div > p", "all"),
        "footbuttons": ("[role=dialog] > footer > button", "all"),
    }),
    "AssistantSettings": ((960, 640), None, {
        "heading": ("main h1", "one"), "paragraphs": ("main > p", "all"), "labels": ("main h2", "all"),
        "who": ("main > div > span", "one"), "signout": ("main > div > button", "one"),
        "select": ("main select", "one"), "budget": ("main input[type=text]", "one"),
        "checks": ("main label:has(input[type=checkbox])", "all"),
        "boxes": ("main label > span[aria-hidden]", "all"),
        "rules": ("main > div[style*='height:1px']", "all"), "delete": ("main > div:last-child > button", "one"),
        "nav": ("nav button", "all"),
    }),
}

if __name__ == "__main__":
    out, dest = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[3])
    work = out / "_pages"
    work.mkdir(parents=True, exist_ok=True)
    data = {screen: {look: measure.run(*measure.page(screen, look, work), out / "_profile")
                     for look in measure.LOOKS} for screen in measure.PARTS}
    dest.write_text('"""A4\'s mockups (Assistant, AssistantBudget, AssistantStart and AssistantSettings .dc.html in\n'
                    'docs/design/mockups) as Chrome lays them out and paints them at 100 %, per look, measured by\n'
                    'assistant_measure.py. Rects are (x, y, w, h), the panel\'s from the right card\'s box; a text is\n'
                    '{text, x, base, w, size, weight, family, color}; colours are Chrome\'s computed strings."""\n\n'
                    '# ruff: noqa: E501\n\nORACLE = ' + pprint.pformat(data, width=110, sort_dicts=False) + "\n",
                    encoding="utf-8", newline="\n")
    print("wrote", dest)
