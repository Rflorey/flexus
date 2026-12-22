"""A mockup's Browser as the app's rows (flexus.app.browser.Row), read from the mockup.

rows("Main") reads docs/design/mockups/Main.dc.html's <nav aria-label="Browser">, and
"Dynamics" and "Multibody" theirs, with html.parser: each row's name, the muted text at its
right, its second line, its icon (from its {{ ic.… }}), how deep it is (from its padding),
whether it is a group and open, the current study and its dot, a selected row, and a
study's mark; and the headings, with RESULTS' study name. So the tests and the screenshot
tool draw the mockups' own rows, read rather than retyped, in the state the mockup shows.

Usage, as a module: rows(screen) -> Mockup (model, studies, results_title, results, open,
selected, current). Run as a script, it prints them.
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple

from flexus.app.browser import Row

MOCKUPS = Path(__file__).resolve().parent.parent / "mockups"
#: The screens that draw a Browser, by their files.
SCREENS = {"Main": "Main.dc.html", "Dynamics": "Dynamics.dc.html",
           "Multibody": "Multibody.dc.html"}
#: The mockups' sections, by their headings, MODEL first (the panel's header).
SECTIONS = ("model", "studies", "results")
ICON = re.compile(r"\{\{\s*ic\.(\w+)\s*\}\}")
PADDING = re.compile(r"padding:0 (\d+)px 0 (\d+)px")


class Mockup(NamedTuple):
    """A mockup's Browser: the model tree's rows at the top, the studies, RESULTS' study
    name and the results; the keys of the groups open, the Selection drawn selected, and
    the key of the current study."""

    model: tuple
    studies: tuple
    results_title: str
    results: tuple
    open: frozenset
    selected: tuple | None
    current: tuple | None


class _Item:
    """A row as read, before it is made a Row."""

    def __init__(self, section, attrs):
        style = attrs.get("style", "")
        self.section = section
        self.expanded = attrs.get("aria-expanded")
        self.current = attrs.get("aria-current") == "true"
        self.tip = attrs.get("title", "")
        self.two_lines = "t.rowH2" in style
        right, left = (int(v) for v in PADDING.search(style).groups())
        self.right = right
        # A group's chevron starts 2 px in, a level 22 px deeper; a row without one keeps its
        # room, so its icon starts where a group's would: 24 px in.
        self.depth = (left - 2) // 22 if self.expanded is not None else (left - 24) // 22
        self.icon = ""
        self.mark = ""
        self.texts = []  # (text, role): "name", "count", "first count", "subtitle"


class _Reader(HTMLParser):
    """Reads the Browser's nav: its headings and its rows, in order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_nav = False
        self.depth = 0  # of elements inside the nav
        self.heading = None  # the heading being read, its texts
        self.headings = []
        self.items = []
        self.item = None
        self.spans = []  # the span roles open, innermost last
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav" and attrs.get("aria-label") == "Browser":
            self.in_nav, self.depth = True, 0
            return
        if not self.in_nav:
            return
        self.depth += 1
        style = attrs.get("style", "")
        if tag == "h2":
            self.in_title = True
            self.heading = {"title": "", "right": ""}
            self.headings.append(self.heading)
        elif tag == "button" and "width:100%" in style:
            self.item = _Item(SECTIONS[len(self.headings) - 1], attrs)
            self.items.append(self.item)
        elif tag == "path" and self.item is not None:
            name = ICON.search(attrs.get("d", "")).group(1)
            if name == "check":
                self.item.mark = "done"
            elif name not in ("chevR", "chevD"):
                self.item.icon = name
        elif tag == "span":
            self.spans.append(self._role(style))

    def _role(self, style):
        if self.item is None:
            return "right" if "padding-right" in style else None
        if "flex-direction:column" in style:
            return "column"
        if "display:flex" in style:
            return "first"
        if "border-radius:50%" in style:
            return "dot"
        if "font-size:{{ t.fsSm }}px" in style:
            inside = [role for role in self.spans if role in ("column", "first")]
            if inside and inside[-1] == "first":
                return "first count"
            return "subtitle" if inside else "count"
        return "name"

    def handle_endtag(self, tag):
        if not self.in_nav:
            return
        if tag == "nav":
            self.in_nav = False
            return
        self.depth -= 1
        if tag == "h2":
            self.in_title = False
        elif tag == "span" and self.spans:
            self.spans.pop()
        elif tag == "button" and self.item is not None:
            self.item = None
        elif tag == "div" and self.heading is not None and not self.in_title:
            self.heading = None

    def handle_data(self, data):
        if not self.in_nav or not data.strip():
            return
        if self.in_title:
            self.heading["title"] += data.strip()
        elif self.item is not None and self.spans and self.spans[-1] in (
                "name", "count", "first count", "subtitle"):
            self.item.texts.append((data.strip(), self.spans[-1]))
        elif self.heading is not None and self.spans and self.spans[-1] == "right":
            self.heading["right"] += data.strip()


def _row(item, key):
    texts = dict((role, text) for text, role in item.texts)
    count = texts.get("count") or texts.get("first count", "")
    if item.expanded is not None:
        kind = "group"
    elif item.section == "studies":
        kind = "study"
    elif item.section == "results":
        kind = "result"
    else:
        kind = "entity"
    selected = item.current and item.section == "model"
    return Row(key, texts.get("name", ""), item.icon, kind, count, texts.get("subtitle", ""),
               "first count" in texts, item.tip, ("mockup",) + key if selected else None,
               item.mark, item.current and item.section == "studies")


def _nest(items, rows, depth=0, at=0):
    """The items from ``at`` on at ``depth``, as rows holding those deeper under them."""
    made = []
    while at < len(items) and items[at][0].depth >= depth:
        item, row = items[at]
        at += 1
        if item.depth > depth:
            continue  # a stray deeper row, which a group would have taken
        if item.expanded == "true":
            children, at = _nest(items, rows, depth + 1, at)
            row = Row(row.key, row.label, row.icon, row.kind, row.count, row.subtitle,
                      row.count_on_first_line, row.tip, row.selects, row.mark, row.current,
                      tuple(children))
        made.append(row)
    return made, at


def rows(screen):
    """The Browser of the mockup ``screen``, "Main", "Dynamics" or "Multibody", as rows."""
    reader = _Reader()
    reader.feed((MOCKUPS / SCREENS[screen]).read_text(encoding="utf-8"))
    by_section = {section: [] for section in SECTIONS}
    opened, selected, current = set(), None, None
    for index, item in enumerate(reader.items):
        key = (item.section, index)
        row = _row(item, key)
        by_section[item.section].append((item, row))
        if item.expanded == "true":
            opened.add(key)
        if row.selects is not None:
            selected = row.selects
        if row.current:
            current = key
    tops = {section: tuple(_nest(by_section[section], None)[0]) for section in SECTIONS}
    titles = {heading["title"].lower(): heading["right"] for heading in reader.headings}
    return Mockup(tops["model"], tops["studies"], titles.get("results", ""), tops["results"],
                  frozenset(opened), selected, current)


def _show(row, depth=0):
    extra = " · ".join(part for part in (row.count, row.subtitle, row.mark,
                                         "current" if row.current else "",
                                         "selected" if row.selects else "") if part)
    print(f"{'  ' * depth}{row.label} [{row.icon}, {row.kind}]" + (f"  {extra}" if extra else ""))
    for child in row.children:
        _show(child, depth + 1)


if __name__ == "__main__":
    for name in sys.argv[1:] or SCREENS:
        mockup = rows(name)
        print(f"== {name}")
        for part in (mockup.model, mockup.studies):
            for row in part:
                _show(row)
        print(f"RESULTS: {mockup.results_title}")
        for row in mockup.results:
            _show(row)
