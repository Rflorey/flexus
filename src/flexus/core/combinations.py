"""The combinations of load cases that a design code asks for: generate() makes them from the
load cases' types, and why() and origin() say what each one is.

EN 1990:2002+A1:2005, with its recommended factors (tables A1.1 and A1.2(B)): expression 6.10,
or 6.10a and 6.10b, for strength; 6.12b for an earthquake; and 6.14b, 6.15b and 6.16b for
service. ASCE/SEI 7-22 and 7-16, for AISC 360's LRFD (clauses 2.3.1 and 2.3.6) and ASD (2.4.1
and 2.4.5). A National Annex, or the building code in force, may change them.

How the load cases act together:

- all the dead cases, always. In EN 1990 each takes the smaller factor by itself where it helps,
  or with ``dead_together`` all of them do, as loads of one source (table A1.2(B), note 3);
- the live cases together, as one action, or with ``leave_out`` any of them, and the roof's live
  cases and the rain's likewise;
- the wind cases, the snow cases, the earthquakes and the temperature cases each one at a time,
  as they are of different directions or arrangements, an earthquake in both senses;
- in ASCE 7, one of the roof live load, the snow and the rain.

A combination that leaves a load out is there because that load can help. So one is left off the
list if it is the same as another, or if it can't govern: if two others differ from it in just
one load's factor, one with more of it and one with less.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from itertools import chain, islice, product
from itertools import combinations as some_of
from math import prod
from numbers import Real
from typing import NamedTuple

from .model.common import ProjectError, check_number, listed
from .model.loads import KINDS, Combination

#: The codes, as the list to choose from calls them.
CODES = {
    "en-6.10": "EN 1990, 6.10",
    "en-6.10ab": "EN 1990, 6.10a and 6.10b",
    "lrfd-22": "AISC LRFD, ASCE 7-22",
    "asd-22": "AISC ASD, ASCE 7-22",
    "lrfd-16": "AISC LRFD, ASCE 7-16",
    "asd-16": "AISC ASD, ASCE 7-16",
}
#: The most combinations generate() makes. A building with a floor, storage, a roof, snow, four
#: wind cases and two earthquakes has about 400 to EN 1990 and 100 to ASCE 7.
MAX_COMBINATIONS = 1000
#: The most it goes through to find those worth having, which are one in seven or more.
_MOST_TRIED = 10 * MAX_COMBINATIONS

# EN 1990: the partial factors of a permanent action, where it is unfavourable and where it is
# favourable, and of a variable one, and the reduction factor of 6.10b
DEAD, DEAD_HELPS, VARIABLE, REDUCED = 1.35, 1.0, 1.5, 0.85


class Expression(NamedTuple):
    """What an expression of EN 1990 takes the loads times: the ``dead`` load's factor where it
    doesn't help, the ``variable`` loads' partial factor, and the ψ that the ``leading`` one of
    those and the ``others`` take besides: 0, 1 or 2 for ψ0, ψ1 or ψ2, or None for none. Where
    they take the same ψ, none leads."""

    dead: float
    variable: float
    leading: int | None
    others: int


#: EN 1990's expressions, by the numbers it gives them (Combination.rule).
EXPRESSIONS = {
    "6.10": Expression(DEAD, VARIABLE, None, 0),
    "6.10a": Expression(DEAD, VARIABLE, 0, 0),
    "6.10b": Expression(REDUCED * DEAD, VARIABLE, None, 0),
    "6.12b": Expression(1.0, 1.0, 2, 2),  # the earthquake leads, times 1
    "6.14b": Expression(1.0, 1.0, None, 0),
    "6.15b": Expression(1.0, 1.0, 1, 2),
    "6.16b": Expression(1.0, 1.0, 2, 2),
}
#: The notes on a combination (Combination.note).
AT_ONE, REVERSED = "dead load at 1.0", "reversed"

#: The types whose load cases act one at a time.
ONE_AT_A_TIME = ("snow", "wind", "earthquake", "temperature")
#: ASCE 7's roof loads, one of which acts at a time.
ROOF = ("roof_live", "snow", "rain")


@dataclass(frozen=True)
class Options:
    """What generate() makes: the ``code`` (CODES); those for ``strength`` and for ``service``
    (EN 1990's characteristic ones, or ASCE 7's D + L), and EN 1990's ``frequent`` and
    ``quasi_permanent`` ones; whether the dead load is taken at 1.0 too, where it helps
    (``dead_at_one``, EN 1990's), each dead case by itself or all of them together
    (``dead_together``), and other loads are left out where they help (``leave_out``). For
    ASCE 7, ``half_live`` takes the live load at 0.5 where it goes with wind, snow or an
    earthquake in LRFD (exception 1 of 2.3.1), and ``sds`` is the earthquake's S_DS, for its
    vertical part, 0.2 S_DS D."""

    code: str = "en-6.10"
    strength: bool = True
    service: bool = True
    frequent: bool = False
    quasi_permanent: bool = False
    dead_at_one: bool = True
    dead_together: bool = False
    leave_out: bool = True
    half_live: bool = False
    sds: float | None = None

    def check(self):
        if self.code not in CODES:
            raise ProjectError(f"The code must be one of {', '.join(CODES)}, not {self.code!r}.")
        for field in fields(self):
            value = getattr(self, field.name)
            if isinstance(field.default, bool) and not isinstance(value, bool):
                raise ProjectError(f"{field.name} must be true or false, not {value!r}.")
        if self.sds is not None:
            if not isinstance(self.sds, Real):  # such as "0.5", in a file
                raise ProjectError("S_DS must be a number.")
            if check_number(self.sds, "S_DS") < 0:
                raise ProjectError("S_DS can't be negative.")

    @property
    def european(self):
        return is_european(self.code)


class Generated(NamedTuple):
    """What generate() makes: the ``combinations``, and the load cases that are in none of them,
    with why: ``left_out`` is {load case id: a sentence}."""

    combinations: list
    left_out: dict


def is_european(code):
    return code.startswith("en")


# ---- making them --------------------------------------------------------------------------

class _TooMany(Exception):
    """There would be more combinations than MAX_COMBINATIONS."""


class _Made(NamedTuple):
    """A combination in the making: the fields of a Combination that vary."""

    factors: dict
    rule: str
    leads: tuple = ()
    without: tuple = ()
    note: str = ""


def generate(load_cases, options, taken=()):
    """The combinations that ``options`` asks for of ``load_cases`` ({id: LoadCase}), as
    Generated. They are numbered ULS-1, SLS-1 and so on (LRFD-1, ASD-1 and SVC-1 for ASCE 7),
    past any name in ``taken``. Raises ProjectError if there would be too many to use."""
    options.check()
    left_out = {lid: reason for lid, case in load_cases.items()
                if (reason := _why_left_out(case, options))}
    cases = {lid: case for lid, case in load_cases.items() if lid not in left_out}
    try:
        return Generated(_numbered(cases, options, taken), left_out)
    except _TooMany:
        raise ProjectError(f"That makes more than {MAX_COMBINATIONS:,} combinations. "
                           f"{_how_to_have_fewer(cases, options)}") from None


def _numbered(cases, options, taken):
    """The combinations that ``options`` asks for of ``cases``, with their names."""
    make = _european if options.european else _american
    names = ("ULS", "SLS") if options.european else (options.code[:-3].upper(), "SVC")
    taken = {name.casefold() for name in taken}
    combinations = []
    for prefix, purpose, groups in zip(names, ("strength", "service"), make(cases, options),
                                       strict=True):
        number = 0
        for made in chain.from_iterable(_worth_having(group) for group in groups):
            number += 1
            while f"{prefix}-{number}".casefold() in taken:
                number += 1
            combinations.append(Combination(
                f"{prefix}-{number}", purpose, made.factors, options.code, made.rule, made.leads,
                made.without, made.note))
            if len(combinations) > MAX_COMBINATIONS:
                raise _TooMany
    return combinations


def _how_to_have_fewer(cases, options):
    ways = ["put loads that always act together in one load case"]
    if options.leave_out:
        ways.insert(0, "don't leave loads out where they help")
    if (options.european and options.dead_at_one and not options.dead_together
            and len(_ids(cases, "dead")) > 1):
        ways.insert(0, "take the dead load cases together")
    text = f"{', '.join(ways[:-1])}, or {ways[-1]}" if len(ways) > 1 else ways[0]
    return f"{text[0].upper()}{text[1:]}."


def _why_left_out(case, options):
    """Why a load case goes in no combination, or None if it does."""
    if case.kind == "other":
        return "Choose its type, which says what factors it takes."
    if options.european:
        if case.psi_factors is None and case.kind == "rain":
            return "EN 1990 gives rain no ψ factors. Type them in the load case."
    elif case.kind == "temperature":
        return "ASCE 7 gives no factors for temperature here. Type its combinations yourself."
    elif case.kind == "earthquake" and options.sds is None:
        return "Give S_DS, for the vertical part of the earthquake."
    return None


def _ids(cases, kind):
    return tuple(lid for lid, case in cases.items() if case.kind == kind)


def _one_by_one(cases, kind):
    """The ways that load cases which act one at a time do."""
    return [(lid,) for lid in _ids(cases, kind)]


def _together(cases, kind, leave_out):
    """The ways that load cases which can act together do: all of them, and with ``leave_out``
    any of them, more of them first."""
    ids = _ids(cases, kind)
    if not leave_out:
        return [ids] if ids else []
    return _any_of(ids)[:-1]


def _any_of(ids):
    """Every choice from ``ids``, more of them first: all of them, to none."""
    if 2 ** len(ids) - 1 > MAX_COMBINATIONS:
        raise _TooMany
    return [some for size in range(len(ids), -1, -1) for some in some_of(ids, size)]


def _picks(*groups):
    """Every choice of one way from each of ``groups``, those that leave fewer of the groups out
    (the way ()) first."""
    if prod(len(ways) for ways in groups) > _MOST_TRIED:
        raise _TooMany
    return sorted(product(*groups), key=lambda pick: pick.count(()))


def _factored(cases, *parts):
    """The factors of a combination, from (ids, factor) ``parts``: in the load cases' order,
    rounded to what they are (1.5 × 0.6 is 0.9), without those that are 0."""
    found = {lid: round(factor, 10) for ids, factor in parts for lid in ids}
    return {lid: found[lid] for lid in cases if found.get(lid)}


def _worth_having(group):
    """The combinations of ``group`` without repeats, and without those that can't govern (see
    the module). Of some that are the same, one that leaves nothing out stays, or else the
    first. One that leaves nothing out always stays: it is what the code says."""
    made = list(islice(group, _MOST_TRIED + 1))
    if len(made) > _MOST_TRIED:
        raise _TooMany
    kept = {}
    for m in made:
        same = frozenset(m.factors.items())
        if m.factors and (same not in kept or (kept[same].without and not m.without)):
            kept[same] = m
    made = [m for m in made if kept.get(frozenset(m.factors.items())) is m]

    listed = {frozenset(m.factors.items()) for m in made}
    beside = {}  # the factors of some loads -> another load -> its factors beside those
    for m in made:
        for one in m.factors.items():
            others = frozenset(m.factors.items()) - {one}
            beside.setdefault(others, {}).setdefault(one[0], []).append(one[1])

    def between(m):
        """Whether two others have more and less of one of its loads, and the rest as it has."""
        itself = frozenset(m.factors.items())
        for lid, factor in itself:
            others = itself - {(lid, factor)}
            line = beside[others][lid]
            if min(line) < factor < max(line) or (
                    others in listed and (min(line) < factor < 0 or 0 < factor < max(line))):
                return True
        return any(min(line) < 0 < max(line) for line in beside.get(itself, {}).values())

    return [m for m in made if not (m.without and between(m))]


# ---- EN 1990 ------------------------------------------------------------------------------

def _european(cases, options):
    """EN 1990's combinations for strength and for service, each as groups that _worth_having
    goes through one by one: its rules for service are for different checks."""
    dead = _ids(cases, "dead")
    # The variable actions, in the load cases' order: how each one's load cases act.
    actions = [ways for ways in (
        *(_together(cases, kind, options.leave_out) for kind in ("live", "roof_live", "rain")),
        *(_one_by_one(cases, kind) for kind in ("snow", "wind", "temperature"))) if ways]
    actions.sort(key=lambda ways: list(cases).index(ways[0][0]))
    picks = _picks(*([*ways, ()] if options.leave_out else ways for ways in actions))

    def rule(number, against=dead, note="", alone=True, quake=None):
        """The combinations of the expression ``number`` (EXPRESSIONS), with each variable
        action leading in turn. The dead cases ``against`` take its factor, and the others,
        which help, DEAD_HELPS. Without ``alone``, the dead load by itself isn't one. ``quake``
        is an earthquake's load case and its sense."""
        dead_factor, variable, lead, other = EXPRESSIONS[number]
        for pick in picks:
            acting = [way for way in pick if way]
            if not acting and not alone:
                continue
            without = tuple(lid for way, ways in zip(pick, actions, strict=True)
                            for lid in _left_out_of(way, ways))
            for leading in acting if acting and lead != other else [()]:
                parts = [((lid,), variable * _psi(cases[lid], lead if way == leading else other))
                         for way in acting for lid in way]
                if quake:
                    parts.append(((quake[0],), quake[1]))
                yield _Made(_factored(cases, (dead, DEAD_HELPS), (against, dead_factor), *parts),
                            number, quake[:1] if quake else leading, without, note)

    strength = []
    if options.strength:
        # Which dead cases don't help: all of them or, if each can by itself, any of them. None
        # is the last rule's.
        sets = [dead]
        if options.dead_at_one and not options.dead_together:
            sets = _any_of(dead)[:-1] or sets
        if options.code == "en-6.10":
            usual = [rule("6.10", some) for some in sets]
        else:  # with less dead load than 6.10a, the dead load alone of 6.10b can't govern
            usual = [*(rule("6.10a", some) for some in sets),
                     *(rule("6.10b", some, alone=False) for some in sets)]
        if options.dead_at_one:  # where all of it helps
            usual.append(rule("6.10" if options.code == "en-6.10" else "6.10b", (), AT_ONE))
        strength = [chain(*usual), chain(*(
            rule("6.12b", note=note, quake=(lid, sense))
            for lid in _ids(cases, "earthquake") for sense, note in ((1.0, ""), (-1.0, REVERSED))
        ))]
    service = [rule(number) for wanted, number in (
        (options.service, "6.14b"), (options.frequent, "6.15b"),
        (options.quasi_permanent, "6.16b")) if wanted]
    return strength, service


def _psi(case, which):
    return 1.0 if which is None else case.psi_factors[which]


def _left_out_of(way, ways):
    """The load cases that ``way`` leaves out, of those in ``ways``, the ways they act: every
    one if none acts, or those that would act beside it. Where they act one at a time, the
    others aren't left out: they have their turn."""
    if not way:
        return tuple(dict.fromkeys(chain(*ways)))
    most = ways[0]  # all that can act together, or one of those that act one at a time
    return tuple(lid for lid in most if lid not in way) if len(most) > 1 else ()


# ---- ASCE 7 -------------------------------------------------------------------------------

class _Rule(NamedTuple):
    """One of ASCE 7's combinations: its ``number``, and the factors of the ``dead``, ``live``,
    ``wind`` and earthquake loads (``quake``) and of the ``roof`` loads: the roof live load, the
    snow and the rain. ``vertical`` is the factor of the earthquake's vertical part, which is
    0.2 S_DS times the dead load. It is made only if there is a load in each group of ``needs``,
    and takes one in a group of ``either``."""

    number: str
    dead: float
    needs: tuple = ()
    either: tuple = ()
    live: float = 0.0
    roof: tuple = (0.0, 0.0, 0.0)
    wind: float = 0.0
    quake: float = 0.0
    vertical: float = 0.0


def _lrfd(edition, half_live):
    """The strength combinations of 2.3.1, and of 2.3.6, for an earthquake."""
    new = edition == "22"
    a = "a" if new else ""  # 7-22 numbers them (1a) to (5a)
    live = 0.5 if half_live else 1.0
    beside = (0.5, 0.3, 0.5) if new else (0.5, 0.5, 0.5)
    leading = (1.6, 1.0, 1.6) if new else (1.6, 1.6, 1.6)
    return [
        _Rule(f"2.3.1 (1{a})", 1.4),
        _Rule(f"2.3.1 (2{a})", 1.2, ("live",), live=1.6, roof=beside),
        _Rule(f"2.3.1 (3{a})", 1.2, ("roof",), live=live, roof=leading),
        _Rule(f"2.3.1 (3{a})", 1.2, ("roof", "wind"), roof=leading, wind=0.5),
        _Rule(f"2.3.1 (4{a})", 1.2, ("wind",), live=live, roof=beside, wind=1.0),
        _Rule(f"2.3.1 (5{a})", 0.9, ("wind",), wind=1.0),
    ], [
        _Rule("2.3.6 (6)", 1.2, ("quake",), live=live, roof=(0.0, 0.15 if new else 0.2, 0.0),
              quake=1.0, vertical=1.0),
        _Rule("2.3.6 (7)", 0.9, ("quake",), quake=1.0, vertical=-1.0),
    ]


def _asd(edition):
    """The allowable stress combinations of 2.4.1, and of 2.4.5, for an earthquake."""
    new = edition == "22"
    a = "a" if new else ""  # 7-22 numbers them (1a) to (7a)
    alone = (1.0, 0.7, 1.0) if new else (1.0, 1.0, 1.0)
    beside = tuple(0.75 * factor for factor in alone)
    return [
        _Rule(f"2.4.1 (1{a})", 1.0),
        _Rule(f"2.4.1 (2{a})", 1.0, ("live",), live=1.0),
        _Rule(f"2.4.1 (3{a})", 1.0, ("roof",), roof=alone),
        _Rule(f"2.4.1 (4{a})", 1.0, ("live", "roof"), live=0.75, roof=beside),
        _Rule(f"2.4.1 (5{a})", 1.0, ("wind",), wind=0.6),
        _Rule(f"2.4.1 (6{a})", 1.0, ("wind",), ("live", "roof"), live=0.75, roof=beside,
              wind=0.75 * 0.6),
        _Rule(f"2.4.1 (7{a})", 0.6, ("wind",), wind=0.6),
    ], [
        _Rule("2.4.5 (8)", 1.0, ("quake",), quake=0.7, vertical=0.7),
        _Rule("2.4.5 (9)", 1.0, ("quake",), ("live", "roof"), live=0.75,
              roof=(0.0, 0.1 if new else 0.75, 0.0), quake=0.525, vertical=0.525),
        _Rule("2.4.5 (10)", 0.6, ("quake",), quake=0.7, vertical=-0.7),
    ]


def _american(cases, options):
    """ASCE 7's combinations for strength (LRFD) or allowable stress (ASD), and D + L for
    service, each as groups, as _european's are."""
    method, edition = options.code.split("-")
    dead = _ids(cases, "dead")
    acting = {"live": _together(cases, "live", options.leave_out),
              "roof": [*_together(cases, "roof_live", options.leave_out),
                       *_one_by_one(cases, "snow"), *_together(cases, "rain", options.leave_out)],
              "wind": _one_by_one(cases, "wind"), "quake": _one_by_one(cases, "earthquake")}

    def combine(rule):
        roof = dict(zip(ROOF, rule.roof, strict=True))
        ways = {
            "live": acting["live"] if rule.live else [],
            "roof": [way for way in acting["roof"] if roof[cases[way[0]].kind]],
            "wind": acting["wind"] if rule.wind else [],
            "quake": acting["quake"] if rule.quake else [],
        }
        if not all(ways[group] for group in rule.needs):
            return
        picks = _picks(*([*found, ()] if group not in rule.needs and (options.leave_out or not
                                                                      found) else found
                         for group, found in ways.items()))
        # With one of the roof loads acting, those of the other types aren't left out either.
        tops = {kind: [way for way in ways["roof"] if cases[way[0]].kind == kind]
                for kind in ROOF}
        for live, top, wind, quake in picks:
            if rule.either and not any({"live": live, "roof": top}[g] for g in rule.either):
                continue
            without = _left_out_of(live, ways["live"]) + _left_out_of(
                top, tops[cases[top[0]].kind] if top else ways["roof"])
            for sense, note in ((1.0, ""), (-1.0, REVERSED)) if quake else ((1.0, ""),):
                vertical = 0.2 * options.sds * rule.vertical if quake else 0.0
                yield _Made(_factored(
                    cases, (dead, rule.dead + vertical), (live, rule.live), (wind, rule.wind),
                    (top, roof[cases[top[0]].kind] if top else 0.0), (quake, sense * rule.quake)),
                    rule.number, (), without, note)

    strength = []
    if options.strength:
        strength = [chain.from_iterable(map(combine, rules)) for rules in (
            _lrfd(edition, options.half_live) if method == "lrfd" else _asd(edition))]
    service = []
    if options.service:
        service = [[_Made(_factored(cases, (dead, 1.0), (live, 1.0)), "D + L" if live else "D",
                          (), _left_out_of(live, acting["live"]))
                    for live in acting["live"] or [()]]]
    return strength, service


# ---- saying what they are -----------------------------------------------------------------

def letters(load_cases, combinations=()):
    """{load case id: its letter in a sum}: "G", or "G1" and "G2" where load cases share one.
    They are ASCE 7's letters (D, L) if one of ``combinations`` is ASCE 7's, else EN 1990's
    (G, Q)."""
    american = any(c.generated and not is_european(c.code) for c in combinations)
    letter = {lid: KINDS[case.kind].asce if american else KINDS[case.kind].en
              for lid, case in load_cases.items()}
    all_of_them = list(letter.values())
    place = {}
    for lid, text in letter.items():
        if all_of_them.count(text) > 1:
            place[text] = place.get(text, 0) + 1
            letter[lid] = f"{text}{place[text]}"
    return letter


def sum_text(factors, letter):
    """The loads of a combination as a sum, "1.35 G + 1.5 Q + 0.9 W", in the order of ``letter``
    (from letters())."""
    text = ""
    for lid, name in letter.items():
        factor = factors.get(lid)
        if factor:
            sign = "−" if factor < 0 else "+"
            text += f" {sign} " if text else sign.strip("+")
            text += f"{abs(factor):.6g} {name}"
    return text


def why(combination, load_cases, leading=True):
    """What sets a generated combination apart from the others of its rule: "Crowd leads", "Wind,
    no crowd, dead load at 1.0", "Crowd leads, finishes at 1.0", "without live load". It is empty
    for one that nothing does, and for a typed one. Without ``leading`` it is what there is to
    say of one of EN 1990's besides which loads lead and which act with them: "No crowd"."""
    c = combination
    if not c.generated:
        return ""
    names = {lid: case.short_name for lid, case in load_cases.items()}
    leads = [names[lid] for lid in c.leads if lid in names]
    others = [lid for lid in c.factors if lid in names and lid not in c.leads
              and load_cases[lid].kind != "dead"]
    # Of a type that acts one at a time, and has several load cases, the text names the one.
    kinds = [case.kind for case in load_cases.values()]
    which = [names[lid] for lid in others if load_cases[lid].kind in ONE_AT_A_TIME
             and kinds.count(load_cases[lid].kind) > 1]
    if not is_european(c.code):
        absent = _absent(c.without, load_cases, by_name=False)
        return ", ".join([*which, *([c.note] if c.note else []),
                          *([f"without {listed(absent, 'or')}"] if absent else [])])
    dead = [lid for lid in c.factors if lid in names and load_cases[lid].kind == "dead"]
    most = max((c.factors[lid] for lid in dead), default=0.0)
    helping = [_in_a_sentence(names[lid]) for lid in dead if c.factors[lid] < most]
    alone = not leads and not others
    if helping:
        note = f"{listed(helping)} at {DEAD_HELPS}"
    elif c.note != AT_ONE:
        note = c.note
    elif alone:
        note = f"at {DEAD_HELPS}"
    else:  # "all" of several, as one of them can be called "Dead load"
        note = f"all dead loads at {DEAD_HELPS}" if len(dead) > 1 else AT_ONE
    if alone:
        return ", ".join(["Dead load alone", *([note] if note else [])])
    absent = _absent(c.without, load_cases, by_name=True)
    parts = []
    if leads and leading:
        verb = " leads" if len(leads) == 1 else " lead"
        parts.append(listed(leads) + (verb if others or not absent else ""))
    if which and leading:
        parts.append(f"with {listed(map(_in_a_sentence, which))}")
    if absent:
        parts.append(f"no {listed(absent, 'or')}")
    if note:
        parts.append(note)
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]


def origin(combination, load_cases):
    """Where a combination comes from: the code's rule and why(), as "6.10 · Crowd leads" or
    "2.3.1 (4), without live load"; or "Typed", for one that a person typed."""
    if not combination.generated:
        return "Typed"
    text = why(combination, load_cases)
    joint = " · " if is_european(combination.code) else ", "
    return combination.rule + (joint + text if text else "")


def _absent(ids, load_cases, by_name):
    """The load cases that are left out, in words: those of a type that is left out whole by the
    type, "live load", and the others by name. With ``by_name`` a load case that is the only one
    of its type goes by its name too."""
    words = []
    for lid in ids:
        if lid not in load_cases:
            continue
        case = load_cases[lid]
        same = [k for k, other in load_cases.items() if other.kind == case.kind]
        whole = set(same) <= set(ids) and not (by_name and len(same) == 1)
        words.append(KINDS[case.kind].word if whole else _in_a_sentence(case.short_name))
    return list(dict.fromkeys(words))


def _in_a_sentence(name):
    """A load case's name inside a sentence: "crowd" for "Crowd", but "LL roof" as it is."""
    first = name.split(" ")[0]
    ordinary = len(first) > 1 and first[0].isupper() and first[1:] == first[1:].lower()
    return name[0].lower() + name[1:] if ordinary else name
