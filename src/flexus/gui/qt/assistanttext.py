"""Words set as the Assistant's mockups set them: paragraphs broken into lines as a browser
breaks them, with runs in other fonts among them (numbers in the mono font, the links to
nodes and members, Claude's **bold** and `code`), and painted word for word where Chrome puts
them.

A line is a list of Run; wrap() makes them, paint() draws one on its baseline.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .studycard import advance, draw_text

__all__ = ["Run", "balanced", "marked", "numbered", "paint", "plain", "width_of", "wrap"]

#: A number on its own, which the steps and the cost set in the mono font: not one in a word,
#: as S355 or N21.
NUMBER = re.compile(r"(?<![A-Za-z0-9])\$?\d+(?:\.\d+)?(?![A-Za-z0-9])")
_MARKUP = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`")
#: Each style's font: (role, weight), the weight None for the paragraph's own.
_STYLES = {"text": ("ui", None), "mono": ("mono", None), "bold": ("ui", 600),
           "code": ("mono", None), "link": ("ui", 500), "head": ("head", None)}


@dataclass
class Run:
    """``text`` in one style, from ``x`` in its line, ``width`` wide; a link's ``data`` is
    what it names."""

    text: str
    style: str = "text"
    data: object = None
    x: float = 0.0
    width: float = 0.0


def plain(text):
    return [(text, "text", None)]


def numbered(text, style="text"):
    """``text`` as pieces (text, style, data), its numbers in the mono font."""
    pieces, at = [], 0
    for found in NUMBER.finditer(text):
        if found.start() > at:
            pieces.append((text[at:found.start()], style, None))
        pieces.append((found[0], "mono", None))
        at = found.end()
    if at < len(text):
        pieces.append((text[at:], style, None))
    return pieces


def marked(text, links=()):
    """``text`` as pieces, with its **bold** and `code` marked, and ``links``, (start, end,
    data) in the text left once the marks are gone, as links."""
    pieces, at = [], 0
    for found in _MARKUP.finditer(text):
        if found.start() > at:
            pieces.append((text[at:found.start()], "text", None))
        bold, code = found[1], found[2]
        pieces.append((bold if bold is not None else code,
                       "bold" if bold is not None else "code", None))
        at = found.end()
    if at < len(text):
        pieces.append((text[at:], "text", None))
    if not links:
        return pieces
    out, start = [], 0
    for words, style, _ in pieces:
        end = start + len(words)
        at = start
        for first, last, data in links:
            if first >= at and last <= end:
                if first > at:
                    out.append((words[at - start:first - start], style, None))
                out.append((words[first - start:last - start], "link", data))
                at = last
        if at < end:
            out.append((words[at - start:], style, None))
        start = end
    return out


def width_of(look, text, style, size, weight):
    role, own = _STYLES[style]
    return advance(look, text, look.px(size), own or weight, role)


def _words(pieces):
    """The pieces cut into words at spaces (a no-break space keeps a word whole), each a list
    of (text, style, data), with None for each new line."""
    words, word = [], []
    for text, style, data in pieces:
        for number, line in enumerate(text.split("\n")):
            if number:
                if word:
                    words.append(word)
                    word = []
                words.append(None)
            for part, chunk in enumerate(line.split(" ")):
                if part and word:
                    words.append(word)
                    word = []
                if chunk:
                    word.append((chunk, style, data))
    if word:
        words.append(word)
    return words


def wrap(look, pieces, width, size="fs", weight=400):
    """The lines of ``pieces`` no wider than ``width``, broken between words, and a word too
    long for a line, as a path, between its letters. An empty line stays."""

    def measure(text, style):
        return width_of(look, text, style, size, weight)

    lines, line = [], []  # line: [text, style, data] to be joined
    used = 0.0

    def end():
        nonlocal line, used
        lines.append(line)
        line, used = [], 0.0

    for word in _words(pieces):
        if word is None:
            end()
            continue
        wide = sum(measure(text, style) for text, style, _ in word)
        gap = measure(" ", "text") if line else 0.0
        if line and used + gap + wide > width + 0.01:
            end()
            gap = 0.0
        if line:
            # The space goes with the runs around it, if they are alike.
            style = line[-1][1] if line[-1][1] == word[0][1] and line[-1][1] != "link" else "text"
            line.append([" ", style, None])
            used += gap
        if not line and wide > width:  # cut it
            for text, style, data in word:
                for letter in text:
                    step = measure(letter, style)
                    if line and used + step > width:
                        end()
                    line.append([letter, style, data])
                    used += step
            continue
        line += [list(piece) for piece in word]
        used += wide
    if line or not lines:
        end()
    return [_runs(look, joined, size, weight) for joined in lines]


def _runs(look, line, size, weight):
    """The line's pieces as Runs, those alike joined, each placed after the one before."""
    runs = []
    for text, style, data in line:
        if runs and runs[-1].style == style and runs[-1].data == data:
            runs[-1].text += text
        else:
            runs.append(Run(text, style, data))
    x = 0.0
    for run in runs:
        run.x, run.width = x, width_of(look, run.text, run.style, size, weight)
        x += run.width
    return runs


def balanced(look, text, width, size="fs", weight=400, style="text"):
    """``text`` wrapped as CSS's text-wrap: balance does it: in as few lines as ``width``
    takes, as even as they can be."""
    pieces = [(text, style, None)]
    lines = wrap(look, pieces, width, size, weight)
    low, high = 0.0, width
    while high - low > 0.5:
        middle = (low + high) / 2
        if len(wrap(look, pieces, middle, size, weight)) > len(lines):
            low = middle
        else:
            high = middle
    return wrap(look, pieces, high, size, weight)


def line_width(line):
    return line[-1].x + line[-1].width if line else 0.0


def paint(painter, look, line, x, baseline, size="fs", weight=400, color="text", links=True):
    """Draw ``line`` from ``x`` on ``baseline``: links in the accent's text colour (left out
    with ``links`` False, for a widget that draws them itself)."""
    for run in line:
        role, own = _STYLES[run.style]
        if run.style == "link":
            if not links:
                continue
        draw_text(painter, look, run.text, x + run.x, baseline, look.px(size), own or weight,
                  role, "accentText" if run.style == "link" else color)
