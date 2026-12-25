"""What the command search finds (Ctrl+K), for any front end: the commands of the window and
the parts of the model as the Browser lists them (flexus.app.browser), ranked.

A front end gives ``search`` the text typed, its commands as plain ``Command`` records, and
the Browser's rows: the model's (``browser.model_rows``) and the studies'
(``browser.study_rows``). It gets a ``Results``: up to COMMAND_ROWS commands, then up to
MODEL_ROWS parts, and how many more parts there are than it lists. A part is listed in the
Browser's own words: a group, which matches by its name, with its count at its right and the
rows under it following it, each "in" the group's name; any other row with "in" the name of
the group it is under.

Matching is by words and in any case: every word typed must occur in the name or, for a
command, in its tip. A name that has a typed word as a whole word ranks first, then one that
has it at the start of a word, then one that has it inside a word; a command whose tip alone
matches ranks last. In a rank, the order the front end gave stays: the ribbon's, the
Browser's. The letters of the name that matched are marked (``Hit.spans``).

The Browser's long lists, the 20,000 members of a big model, are searched by their names, as
``LazyRows`` give them, and only the rows shown are made.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass

from . import browser as listing

__all__ = ["COMMAND_ROWS", "MODEL_ROWS", "Command", "Hit", "Results", "search", "words"]

#: How many rows of each section the popup lists.
COMMAND_ROWS, MODEL_ROWS = 5, 4
#: The rank of a name that has a word typed as a whole word, at the start of a word, inside
#: one; and of a tip that has it at the start of a word, anywhere.
WHOLE, STARTS, INSIDE, TIP_STARTS, TIP = range(5)
#: What the rows under a study, and the studies' own, are "in".
STUDIES = "Studies"


@dataclass(frozen=True)
class Command:
    """A command of the window, as plain data. ``where`` says where it lives ("Loads ▸ Loads"),
    ``shortcut`` its key ("Ctrl+E"), ``icon`` the ribbon's icon; while it is off (``enabled``
    False), ``why`` says why. ``key`` names it for the front end that runs it; ``parent``
    names what it is under, if that can be off too (a menu's button): the front end looks at
    both when it is chosen."""

    key: object
    name: str
    tip: str = ""
    where: str = ""
    shortcut: str = ""
    icon: str = ""
    enabled: bool = True
    why: str = ""
    parent: object = None


@dataclass(frozen=True)
class Hit:
    """A row of the popup. ``kind`` is "command" or "part"; ``label`` its name, with ``spans``,
    the (start, end) of each run of it that matched; ``right`` the muted text at its right;
    ``ref`` the Command, or the Browser's Row of the part; ``follower`` that it is listed
    only for standing under a group that matched."""

    kind: str
    label: str
    icon: str
    right: str
    spans: tuple = ()
    shortcut: str = ""
    enabled: bool = True
    ref: object = None
    follower: bool = False


@dataclass(frozen=True)
class Results:
    """What ``search`` found: ``commands``, then ``parts``, and ``more`` parts not listed."""

    query: str
    commands: tuple = ()
    parts: tuple = ()
    more: int = 0

    @property
    def hits(self):
        """Every row in the order the popup lists them."""
        return (*self.commands, *self.parts)

    def __bool__(self):
        return bool(self.commands or self.parts)


def words(query):
    """The words of ``query``: lower case, split at spaces."""
    return query.casefold().split()


def _starts_a_word(name, at):
    return at == 0 or not name[at - 1].isalnum()


def _whole_word(name, at, size):
    end = at + size
    return _starts_a_word(name, at) and (end == len(name) or not name[end].isalnum())


def _rank_in(name, tokens):
    """How well ``name`` (lower case) holds every one of ``tokens``: WHOLE, STARTS or INSIDE,
    the worst of its words'; or None if a word isn't in it."""
    worst = WHOLE
    for token in tokens:
        at = name.find(token)
        if at < 0:
            return None
        best = INSIDE
        size = len(token)
        while at >= 0:
            if _whole_word(name, at, size):
                best = WHOLE
                break
            if best == INSIDE and _starts_a_word(name, at):
                best = STARTS
            at = name.find(token, at + 1)
        worst = max(worst, best)
    return worst


def _spans(name, tokens):
    """The (start, end) runs of ``name`` that ``tokens`` matched, the first whole-word or
    word-start occurrence of each, else its first; overlapping runs joined."""
    lower = name.casefold()
    if len(lower) != len(name):  # a letter that case-folds to several: no marks, not wrong ones
        return ()
    runs = []
    for token in tokens:
        size = len(token)
        at = lower.find(token)
        chosen = at
        while at >= 0:
            if _whole_word(lower, at, size):
                chosen = at
                break
            if _starts_a_word(lower, at) and not _starts_a_word(lower, chosen):
                chosen = at
            at = lower.find(token, at + 1)
        if chosen >= 0:
            runs.append((chosen, chosen + size))
    joined = []
    for start, end in sorted(runs):
        if joined and start <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(end, joined[-1][1]))
        else:
            joined.append((start, end))
    return tuple(joined)


def _command_rank(command, tokens):
    rank = _rank_in(command.name.casefold(), tokens)
    if rank is not None:
        return rank
    # Words may be shared between the name and the tip: "Delete" and "selected".
    both = f"{command.name} {command.tip}".casefold()
    if _rank_in(both, tokens) is None:
        return None
    tip = _rank_in(command.tip.casefold(), tokens)
    return TIP_STARTS if tip is not None and tip <= STARTS else TIP


def _commands(tokens, commands):
    found = []
    for order, command in enumerate(commands):
        rank = _command_rank(command, tokens)
        if rank is not None:
            found.append((rank, order, command))
    found = heapq.nsmallest(COMMAND_ROWS, found, key=lambda item: item[:2])
    return tuple(Hit("command", command.name, command.icon,
                     command.where if command.enabled else command.why,
                     _spans(command.name, tokens) if rank <= INSIDE else (),
                     command.shortcut, command.enabled, command)
                 for rank, _order, command in found)


def _in(parent):
    return f"in {parent}" if parent else ""


def _part_hit(row, parent, tokens, follower=False):
    right = row.count if row.kind == "group" and not follower else _in(parent)
    return Hit("part", row.label, row.icon, right or _in(parent),
               () if follower else _spans(row.label, tokens), enabled=True, ref=row,
               follower=follower)


def _actionable(row):
    return row.kind in ("group", "study") or row.selects is not None


class _Scan:
    """The units the Browser's rows give: a row that matches, with the rows under it if it is
    a group, or a run of rows of a long list. Each is (rank, order, size, make), ``make(n)``
    giving its first n hits."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.units = []
        self.order = 0

    def add(self, rank, size, make):
        self.units.append((rank, self.order, size, make))
        self.order += 1

    def rows(self, rows, parent):
        tokens = self.tokens
        for row in rows:
            if row.kind in ("heading", "note") or not _actionable(row):
                continue
            rank = _rank_in(row.label.casefold(), tokens)
            if rank is not None and row.kind == "group":
                self._group(row, parent, rank)
            elif rank is not None:
                self.add(rank, 1, lambda n, row=row, parent=parent: [
                    _part_hit(row, parent, tokens)])
            elif row.children:
                self._under(row)

    def _group(self, group, parent, rank):
        tokens = self.tokens
        children = group.children
        if not isinstance(children, listing.LazyRows):
            # Headings and notes aren't listed, so they count for nothing: neither in the
            # group's size nor against the rows it is allowed.
            children = [child for child in children if child.kind not in ("heading", "note")]

        def make(n):
            hits = [_part_hit(group, parent, tokens)]
            for child in children[:max(n - 1, 0)]:
                if child.kind not in ("heading", "note"):
                    hits.append(_part_hit(child, group.label, tokens, follower=True))
            return hits

        self.add(rank, 1 + len(children), make)

    def _under(self, group):
        children = group.children
        if isinstance(children, listing.LazyRows):
            self._lazy(children, group.label)
        else:
            self.rows(children, group.label)

    def _lazy(self, children, parent):
        """The rows of a long list whose names match, by their names, none of them made."""
        tokens = self.tokens
        name = children.name
        if len(tokens) == 1:
            token = tokens[0]
            hits = [(i, rank) for i, key in enumerate(children.keys)
                    if token in (n := name(key).casefold())
                    and (rank := _rank_in(n, tokens)) is not None]
        else:
            hits = []
            for i, key in enumerate(children.keys):
                rank = _rank_in(name(key).casefold(), tokens)
                if rank is not None:
                    hits.append((i, rank))
        for rank in sorted({rank for _i, rank in hits}):
            at = [i for i, found in hits if found == rank]
            self.add(rank, len(at), lambda n, at=at: [
                _part_hit(children[i], parent, tokens) for i in at[:n]])


def _parts(tokens, rows, studies):
    scan = _Scan(tokens)
    scan.rows(rows, "")
    scan.rows(studies, STUDIES)
    # A run of rows of a long list is one unit with a rank, and its rows keep their order.
    units = sorted(scan.units, key=lambda unit: unit[:2])
    total = sum(unit[2] for unit in units)
    hits, room = [], MODEL_ROWS
    for _rank, _order, _size, make in units:
        if room <= 0:
            break
        hits += make(room)
        room = MODEL_ROWS - len(hits)
    shown = tuple(hits[:MODEL_ROWS])
    return shown, total - len(shown)


def search(query, commands=(), rows=(), studies=()):
    """What ``query`` finds among ``commands`` (Command records, in the order the ribbon has
    them), the Browser's model ``rows`` and its study rows ``studies``. A query with no word
    finds nothing."""
    tokens = words(query)
    if not tokens:
        return Results(query)
    parts, more = _parts(tokens, rows, studies)
    return Results(query, _commands(tokens, commands), parts, max(more, 0))
