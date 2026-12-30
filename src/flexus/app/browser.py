"""What the Browser lists, for any front end: the model tree, the studies and the results of
the current study, as the mockups' Browser lists them (docs/design/mockups/Main.dc.html),
and the selection the Browser shares with the 3D view, Properties and the status bar.

A Row is one row of the Browser: its name, icon, the muted text at its right, a second line,
what it selects, and the rows under it. The model tree lists the project's parts, Geometry,
Materials, Sections, Supports, Connections and Loads, with every entity under them. The
lists that can be long, the nodes, members, supports, releases and loads, are LazyRows: a
row is made only when asked for, so a project of 20,000 members costs nothing until its
members are listed. A Selection is (kind, key): ("node", 3), ("member", 7), ("section",
"IPE 300"), ("material", "Steel") or ("self_weight", None); and from a row under Loads,
("node_load", (1, 3)) or ("member_load", (1, 7)): the load at a node or on a member, with the
load case it is in, which Properties lists for editing, and the 3D view marks as it marks the
node or member. Design, the last row, is ("design", None): the project's design code.

A project with one load case and no combinations lists its loads under Loads. One with more
(by_case) lists its load cases there, ("load_case", 2), each with its loads under it, and
its Combinations, ("combination", 5), after them.

What has no engine yet stays hidden: Damping, Time functions and the parts of a multibody
model, and every kind of study but Static, Modal and Buckling (flexus.app.studies).
"""

from __future__ import annotations

import bisect
import functools
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..core import combinations, units
from ..core.model.design import CODES
from ..core.model.loads import KINDS, PURPOSES
from ..core.model.project import support_type
from . import sectioncalc, views
from . import studies as runs

__all__ = ["DEFAULT_OPEN", "PARTS", "SELF_WEIGHT_IS_A_LOAD", "TABLE_OF", "LazyRows",
           "Row", "base", "by_case", "case_text",
           "description", "row_selection",
           "exists", "filter_section", "filtered", "find", "head_of", "highlight_of", "model_rows",
           "note_row", "nothing_matches",
           "path_of",
           "opened_at_first", "part_counts", "result_rows", "selected_text", "source_of",
           "study_rows", "with_current_case"]

#: The model's parts, as the mockups list them, with their icons. Combinations comes after
#: them, once there are any, or several load cases to combine (by_case), and Design last.
PARTS = (("Geometry", "geometry"), ("Materials", "material"), ("Sections", "section"),
         ("Supports", "support"), ("Connections", "connection"), ("Loads", "load"))
#: Each shape of section's icon, the section calculator's.
_SHAPE_ICONS = {shape: icon for shape, _name, icon in sectioncalc.SHAPES}
#: D4: Self-weight is listed under Loads, first, while the study's settings turn it on, and
#: counted with them, as the mockups list it as a load case.
SELF_WEIGHT_IS_A_LOAD = True
#: D9: Sections and Loads are open when a project is opened or started, as the FEA mockup
#: shows them, if each holds no more rows than this.
DEFAULT_OPEN = 10
#: How many ends each kind of end release frees, and how a release row says which.
RELEASED_ENDS = {"none": 0, "start": 1, "end": 1, "both": 2}
RELEASE_WORDS = {"start": "start", "end": "end", "both": "both ends"}
RELEASE_TIPS = {"start": "the start", "end": "the end", "both": "both ends"}
#: The table of the model that opens when a group row is double-clicked, by the row's key (U9):
#: Loads opens Point loads, and Design, the members' buckling lengths.
TABLE_OF = {("group", "Nodes"): "nodes", ("group", "Members"): "members",
            ("part", "Sections"): "sections", ("part", "Materials"): "materials",
            ("part", "Supports"): "supports", ("part", "Loads"): "node_loads",
            ("part", "Design"): "member_design"}
#: The row each table's rows are listed under, drawn highlighted while the table is shown. Design
#: has none under it.
SOURCE_OF = {**{name: key for key, name in TABLE_OF.items() if key != ("part", "Design")},
             "member_loads": ("part", "Loads")}
#: The titles the tips of those rows name the tables by.
TABLE_TITLES = {"nodes": "Nodes", "members": "Members", "sections": "Sections",
                "materials": "Materials", "supports": "Supports", "node_loads": "Point loads",
                "member_design": "Member design"}
#: The minus sign, which the Browser writes negative numbers with.
MINUS = "−"
#: How Properties heads Self-weight, and what it says of it.
SELF_WEIGHT = "Gravity on every member, downwards (−Z)"


@dataclass(frozen=True)
class Row:
    """A row of the Browser.

    ``key`` names it whatever else changes, as ("part", "Sections"), ("member", 7),
    ("study", 2), ("result", 1, "deflected"), ("table", 1, "Reactions"), ("modes", 2),
    ("mode", 2, 1), ("heading", "results"), a study named by its id. ``kind``
    is "group" (it has rows under it, ``children``), "entity" (it stands for a part of the
    model, ``selects``), "study", "result", "heading" or "note". ``count`` is the muted text
    at its right (a heading's: RESULTS' study name); ``subtitle``, a second line, which
    makes the row taller; ``count_on_first_line`` puts a two-line row's count on its first
    line, as Multibody's Boom, rather than centred. ``mark`` is a study's state
    (flexus.app.studies.STATES); ``current`` marks the current study, or load case, or the
    result that the 3D view draws."""

    key: tuple
    label: str
    icon: str = ""
    kind: str = "entity"
    count: str = ""
    subtitle: str = ""
    count_on_first_line: bool = False
    tip: str = ""
    selects: tuple | None = None
    mark: str = ""
    current: bool = False
    children: Sequence = ()
    #: Whether it is drawn muted, as a result of a study whose results are out of date is.
    muted: bool = False
    #: Whether ``count`` is a sum, "1.35 G + 1.5 Q", drawn in the font of the numbers.
    mono: bool = False

    @property
    def acts(self):
        """Whether a click does something: a group, a row that selects, a study, a result."""
        return self.kind in ("group", "study", "result") or self.selects is not None

    @property
    def tall(self):
        """Whether it is as high as two lines: it has a second one, or it is the current study,
        whose state is one."""
        return bool(self.subtitle) or (self.current and self.kind == "study")

    @property
    def lit(self):
        """Whether it is drawn as a selected row is, whatever is selected: the current study, and
        the result that the 3D view draws."""
        return self.current and self.kind in ("study", "result")


class LazyRows(Sequence):
    """Rows made only when asked for: one for each of ``keys``, the rows' keys in order and
    sorted, made by ``make(key)``, the 512 asked for last kept. ``locate(selection)`` gives
    the key of the row that stands for a Selection, or None; ``name(key)`` a row's name
    without making it, for the filter. Their rows have none under them."""

    def __init__(self, keys, make, locate=None, name=None):
        self.keys = keys
        self._make = functools.lru_cache(maxsize=512)(make)
        self._locate = locate or (lambda _selection: None)
        self.name = name or (lambda key: make(key).label)

    def __len__(self):
        return len(self.keys)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        return self._make(self.keys[index])

    def index_of(self, key):
        """Where the row with ``key`` is, by bisection, or None."""
        at = bisect.bisect_left(self.keys, key)
        return at if at < len(self.keys) and self.keys[at] == key else None

    def find(self, selection):
        """Where the row that stands for ``selection`` is, or None."""
        key = self._locate(selection)
        return None if key is None else self.index_of(key)

    def only(self, keys):
        """These rows, but only those of ``keys`` (in these rows' order, a part of them)."""
        return type(self)(keys, self._make.__wrapped__, self._locate, self.name)


class _InOrder(LazyRows):
    """LazyRows whose keys aren't sorted, so few (1,000 combinations) that looking through
    them costs nothing."""

    def index_of(self, key):
        return next((at for at, other in enumerate(self.keys) if other == key), None)


def counted(n, one, many=None):
    """"1 member", "3 members"."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


def length_text(value):
    """A length (m) in the length unit shown: "36 m", "118.1 ft"."""
    return f"{units.fmt_display('length', value)} {units.unit('length')}"


def signed(value):
    """A number as units.fmt writes it, with a minus sign rather than a hyphen."""
    return units.fmt(value).replace("-", MINUS)


def by_case(project):
    """Whether the loads of ``project`` are listed by load case, and its combinations with
    them: if there are any, or several load cases."""
    return views.several_loads(project)


def case_text(case):
    """What a load case holds: "own weight", "24 loads", "own weight, 3 loads", "no loads"."""
    parts = (["own weight"] if case.self_weight else []) + (
        [counted(case.count, "load")] if case.count else [])
    return ", ".join(parts) or "no loads"


def _loads(project):
    if by_case(project):
        return counted(len(project.load_cases), "load case")
    case = project.load_case()
    return counted(case.count + (SELF_WEIGHT_IS_A_LOAD and case.self_weight), "load")


def part_counts(project):
    """What the muted text at the right of each of the model's parts says of ``project``,
    by PARTS's titles, and of its Combinations (by_case) and its Design. Loads counts Self-weight
    while it is on (D4), or the load cases."""
    materials = project.materials
    releases = sum(RELEASED_ENDS[m.releases] for m in project.members.values())
    several = {"Combinations": counted(len(project.combinations), "combination")} if by_case(
        project) else {}
    return {
        "Geometry": (f"{counted(len(project.members), 'member')} · "
                     f"{counted(len(project.nodes), 'node')}"),
        "Materials": next(iter(materials)) if len(materials) == 1 else str(len(materials)),
        "Sections": str(len(project.sections)),
        "Supports": str(len(project.supports)),
        "Connections": counted(releases, "release"),
        "Loads": _loads(project),
        **several,
        "Design": CODES[project.design.code].short if project.design.code else "no code",
    }


# ---- the model tree ---------------------------------------------------------------------------

def _group(key, label, icon, count, children):
    """A group, or with nothing under it, a row that can't open (R1.5)."""
    name = TABLE_OF.get(key)
    tip = f"Double-click to open the {TABLE_TITLES[name]} table." if name else ""
    return Row(key, label, icon, "group" if len(children) else "entity", count, tip=tip,
               children=children)


def _lazy(prefix, ids, make, kind):
    """LazyRows of ``ids``, sorted, keyed (prefix, id), standing for (kind, id)."""
    return LazyRows([(prefix, i) for i in sorted(ids)], make,
                    lambda s: (prefix, s[1]) if s is not None and s[0] == kind else None,
                    _numbered_name(kind))


def _numbered_name(kind):
    word = "Node " if kind == "node" else "Member "
    return lambda key: f"{word}{key[-1]}"


def _where(xyz):
    return f"({', '.join(signed(units.to_display('length', v)) for v in xyz)})"


def _geometry(project):
    nodes, members = project.nodes, project.members

    def node(key):
        nid = key[1]
        where = _where(nodes[nid])
        tip = f"Node {nid} at {where} {units.unit('length')}"
        return Row(key, f"Node {nid}", "pickNode", count=where, tip=tip,
                   selects=("node", nid))

    def member(key):
        mid = key[1]
        m = members[mid]
        length = length_text(project.member_length(mid))
        return Row(key, f"Member {mid}", "member", count=m.section,
                   tip=f"Member {mid}: node {m.start} to {m.end}, {length}, {m.section}, "
                       f"{m.material}", selects=("member", mid))

    children = ()
    if nodes or members:
        children = (_group(("group", "Nodes"), "Nodes", "pickNode", str(len(nodes)),
                           _lazy("node", nodes, node, "node")),
                    _group(("group", "Members"), "Members", "member", str(len(members)),
                           _lazy("member", members, member, "member")))
    return _group(("part", "Geometry"), "Geometry", "geometry", part_counts(project)["Geometry"],
                  children)


def _users(project, attribute, name):
    return sum(1 for m in project.members.values() if getattr(m, attribute) == name)


def section_icon(section):
    """The icon of a section's shape, the one that the section calculator lists it with; or an I's
    for a section whose properties are typed in."""
    return _SHAPE_ICONS.get(section.shape, "section")


def _materials(project):
    rows = []
    for name, material in project.materials.items():
        users = counted(_users(project, "material", name), "member")
        tip = (f"{name}: E {units.fmt_display('modulus', material.E)} "
               f"{units.unit('modulus')}, ν {units.fmt(material.nu)}, ρ "
               f"{units.fmt_display('density', material.rho)} {units.unit('density')}. "
               f"Used by {users}.")
        rows.append(Row(("material", name), name, "material", tip=tip,
                        selects=("material", name)))
    return _group(("part", "Materials"), "Materials", "material",
                  part_counts(project)["Materials"], tuple(rows))


def _sections(project):
    rows = []
    for name, section in project.sections.items():
        users = counted(_users(project, "section", name), "member")
        size = section.size_text()
        # a catalogue size named after itself, "IPE 300", isn't said twice
        said = f"{name}: {size}." if size != name else f"{name}."
        rows.append(Row(("section", name), name, section_icon(section),
                        tip=f"{said} Used by {users}.", selects=("section", name)))
    return _group(("part", "Sections"), "Sections", "section", part_counts(project)["Sections"],
                  tuple(rows))


def _supports(project):
    supports, planar = project.supports, project.settings.planar

    def support(key):
        nid = key[1]
        kind = support_type(supports[nid], planar)
        return Row(key, f"Node {nid}", "support", count=kind, tip=f"Node {nid}: {kind}",
                   selects=("node", nid))

    return _group(("part", "Supports"), "Supports", "support", part_counts(project)["Supports"],
                  _lazy("support", supports, support, "node"))


def _connections(project):
    members = project.members
    released = [mid for mid, m in members.items() if m.releases != "none"]

    def release(key):
        mid = key[1]
        ends = members[mid].releases
        return Row(key, f"Member {mid}", "connection", count=RELEASE_WORDS[ends],
                   tip=f"Member {mid}: released at {RELEASE_TIPS[ends]}", selects=("member", mid))

    return _group(("part", "Connections"), "Connections", "connection",
                  part_counts(project)["Connections"],
                  _lazy("release", released, release, "member"))


#: A node load's components, with their quantities, as the Browser names them.
FORCES = (("Fx", "fx"), ("Fy", "fy"), ("Fz", "fz"))
MOMENTS = (("Mx", "mx"), ("My", "my"), ("Mz", "mz"))
LINE_LOADS = (("wx", "wx"), ("wy", "wy"), ("wz", "wz"))


def _components(load, names, quantity):
    """"Fx 5, Fz −10 kN": the components of ``load`` that aren't 0, or ""."""
    parts = [f"{name} {signed(units.to_display(quantity, getattr(load, attr)))}"
             for name, attr in names if getattr(load, attr)]
    return f"{', '.join(parts)} {units.unit(quantity)}" if parts else ""


def load_text(load):
    """What a node load or member load is, as its row says it."""
    if hasattr(load, "axes"):
        text = _components(load, LINE_LOADS, "line_load")
        return f"local {text}" if load.axes == "local" else text
    return " · ".join(part for part in (_components(load, FORCES, "force"),
                                        _components(load, MOMENTS, "moment")) if part)


def _loads_of(project, lid):
    """The rows of the loads of the load case ``lid``, its own weight first."""
    case = project.load_cases[lid]
    node_loads, member_loads = case.node_loads, case.member_loads
    weight = SELF_WEIGHT_IS_A_LOAD and case.self_weight
    keys = ([("load", 0, (lid, 0))] if weight else []) + [
        ("load", 1, (lid, n)) for n in sorted(node_loads)] + [
        ("load", 2, (lid, m)) for m in sorted(member_loads)]

    def load(key):
        _, rank, (_, i) = key
        if rank == 0:
            return Row(key, "Self-weight", "weight", tip=f"Self-weight: {SELF_WEIGHT.lower()}",
                       selects=("self_weight", None))
        if rank == 1:
            text = load_text(node_loads[i])
            return Row(key, f"Node {i}", "load", count=text, tip=f"Node {i}: {text}",
                       selects=("node", i))
        text = load_text(member_loads[i])
        axes = "member" if member_loads[i].axes == "local" else "global"
        return Row(key, f"Member {i}", "crowd", count=text,
                   tip=f"Member {i}: {text}, along the whole member, in {axes} axes",
                   selects=("member", i))

    def locate(selection):
        if selection is None:
            return None
        kind, key = selection
        return {"self_weight": ("load", 0, (lid, 0)), "node": ("load", 1, (lid, key)),
                "member": ("load", 2, (lid, key)), "node_load": ("load", 1, key),
                "member_load": ("load", 2, key)}.get(kind)

    def name(key):
        return ("Self-weight", "Node", "Member")[key[1]] + (f" {key[2][1]}" if key[1] else "")

    return LazyRows(keys, load, locate, name)


def case_icon(case):
    """The mockups' icon of a load case: of what it holds, if that is the members' own weight
    alone, or else of its type."""
    if case.self_weight and not case.count:
        return "weight"
    return {"live": "crowd", "roof_live": "crowd", "wind": "wind"}.get(case.kind, "load")


def _case_tip(project, lid):
    case = project.load_cases[lid]
    kind = "" if case.kind == "other" else f"{KINDS[case.kind].name.lower()} "
    tip = f"{case.name}: {kind}load case, {case_text(case)}."
    return f"{tip} New loads go into it." if lid == project.current_case else tip


def _case_row(project, lid):
    case = project.load_cases[lid]
    loads = _loads_of(project, lid) if case.count else ()
    return Row(("case", lid), case.name, case_icon(case), "group" if loads else "entity",
               case_text(case), tip=_case_tip(project, lid), selects=("load_case", lid),
               current=lid == project.current_case, children=loads)


def with_current_case(rows, project):
    """``rows``, the model tree of ``project`` as it was made (model_rows), now that another of
    its load cases is the current one: every row but those two cases' as it is."""
    def marked(row):
        current = row.key == ("case", project.current_case)
        if row.current == current:
            return row
        return replace(row, current=current, tip=_case_tip(project, row.key[1]))

    return tuple(replace(part, children=tuple(marked(row) for row in part.children))
                 if part.key == ("part", "Loads") and by_case(project) else part for part in rows)


def source_of(table, case=None):
    """The key of the row that the rows of ``table`` are listed under, or None: of a table of loads
    that holds those of the load case with id ``case`` alone, that load case's."""
    source = SOURCE_OF.get(table)
    return ("case", case) if case is not None and source == ("part", "Loads") else source


def _loads_part(project):
    if by_case(project):
        rows = tuple(_case_row(project, lid) for lid in project.load_cases)
    else:
        rows = _loads_of(project, project.current_case)
    return _group(("part", "Loads"), "Loads", "load", part_counts(project)["Loads"], rows)


def _combinations_part(project):
    cases, held = project.load_cases, project.combinations
    letter = combinations.letters(cases, held.values())

    def combination(key):
        c = held[key[1]]
        loads = combinations.sum_text(c.factors, letter)
        return Row(key, c.name, count=loads or "no loads", mono=bool(loads),
                   tip=f"{c.name}: {loads or 'no loads'}\n{combinations.origin(c, cases)}",
                   selects=("combination", key[1]))

    groups = []
    for purpose, title in PURPOSES.items():
        keys = [("combination", cid) for cid, c in held.items() if c.purpose == purpose]
        if keys:
            groups.append(Row(("combinations", purpose), title, kind="group",
                              count=str(len(keys)), children=_InOrder(
                                  keys, combination, lambda selection: selection,
                                  lambda key: held[key[1]].name)))
    return _group(("part", "Combinations"), "Combinations", "combo",
                  part_counts(project)["Combinations"], tuple(groups))


def _design_part(project):
    code = project.design.code
    name = CODES[code].name if code else "No design code chosen"
    row = _group(("part", "Design"), "Design", "design", part_counts(project)["Design"], ())
    return replace(row, tip=f"{name}. {row.tip}", selects=("design", None))


def model_rows(project):
    """The model tree of ``project`` (R1): its parts, in the mockups' order, with every
    entity under them, the long lists made only when asked for."""
    rows = (_geometry(project), _materials(project), _sections(project), _supports(project),
            _connections(project), _loads_part(project))
    if by_case(project):
        rows += (_combinations_part(project),)
    return (*rows, _design_part(project))


def opened_at_first(rows):
    """D9: the keys of the groups open when a project is opened or started: Sections and
    Loads, if each holds no more than DEFAULT_OPEN rows."""
    return {row.key for row in rows if row.key in (("part", "Sections"), ("part", "Loads"))
            and row.kind == "group" and len(row.children) <= DEFAULT_OPEN}


# ---- studies and results --------------------------------------------------------------------

def heading(name, right=""):
    """The heading row over the studies or the results."""
    return Row(("heading", name.lower()), name, kind="heading", count=right)


def study_rows(studies, current):
    """The rows of ``studies`` (flexus.app.studies.Study), ``current`` the id of the
    current one: it spells its state on a second line, the others show a mark."""
    rows = []
    for study in studies:
        on = study.id == current
        tip = f"{study.title}: {study.line}" + (f"\n\n{study.note}" if study.note else "")
        rows.append(Row(("study", study.id), study.title, runs.ICONS[study.kind], "study",
                        subtitle=study.line if on else "", tip=tip,
                        mark="" if study.state == runs.NOT_RUN else study.state, current=on))
    return tuple(rows)


#: A static study's results: (what the row is, name, icon, tip); the key is (what, study id,
#: name).
STATIC_RESULTS = (
    ("result", "deflected", "Deflected shape", "deformed",
     "Show the deflected shape in the 3D view"),
    ("result", "stress", "Stress", "stress", "Show the stress in the 3D view"),
    ("table", "Displacements", "Displacements", "disp",
     "Show the Displacements table in the bottom panel"),
    ("table", "Member forces", "Member forces", "forces",
     "Show the Member forces table in the bottom panel"),
    ("table", "Reactions", "Reactions", "reactions",
     "Show the Reactions table in the bottom panel"),
)
#: The 3D view's name of each mode study's shapes, and what each mode's value is.
MODE_VIEWS = {runs.MODAL: views.MODES, runs.BUCKLING: views.BUCKLING}


def _mode_value(kind, value):
    return f"{units.fmt(value)} Hz" if kind == runs.MODAL else f"λ = {units.fmt(value)}"


def _modes_group(sid, kind, values, shown):
    """The group of a study's modes: "Modes 1–6", which says the mode the 3D view shows or
    last showed (``shown``, from 0), and a row for each mode under it."""
    count = len(values)
    word = "Modes" if kind == runs.MODAL else "Buckling modes"
    label = f"{word} 1–{count}" if count > 1 else f"{word[:-1]} 1"
    shown = min(max(shown, 0), count - 1)
    value = values[shown]
    current = (f"current: {shown + 1}, "
               + (f"f = {units.fmt(value)} Hz" if kind == runs.MODAL else _mode_value(kind, value)))
    icon = runs.ICONS[kind]
    modes = tuple(Row(("mode", sid, k), f"Mode {k}", icon, "result",
                      count=_mode_value(kind, value), tip=f"Show mode {k} in the 3D view")
                  for k, value in enumerate(values, 1))
    return Row(("modes", sid), label, icon, "group", subtitle=current, children=modes)


def result_rows(sid, kind, results, modes, stale=False, view=None):
    """The rows of the results of the study ``sid``, of ``kind`` (R5.2), or () if it has none:
    those of
    ``results``, ``modes`` the mode the 3D view shows or last showed in each view of shapes
    ({view: mode from 0}, as ViewTab.modes). With ``stale``, the results are out of date, and
    the rows are muted. While the 3D view shows a diagram of a member force (``view``, one of
    flexus.app.views.FORCES), Member forces is current, as the Diagrams, Undo and Envelope
    mockups have it; no mockup marks another result."""
    rows = _result_rows(sid, kind, results, modes)
    if view in views.FORCES:
        rows = tuple(replace(row, current=True) if row.key[2:] == ("Member forces",) else row
                     for row in rows)
    return _muted(rows) if stale else rows


def _muted(rows):
    return tuple(replace(row, muted=True, children=_muted(row.children))
                 if isinstance(row.children, tuple) else replace(row, muted=True)
                 for row in rows)


def _result_rows(sid, kind, results, modes):
    if results is None or not results.has(kind):
        return ()
    if kind == runs.STATIC:
        return tuple(Row((what, sid, key), name, icon, "result", tip=tip)
                     for what, key, name, icon, tip in STATIC_RESULTS)
    values = [float(v) for v in (results.modal.frequencies if kind == runs.MODAL
                                 else views.buckling_factors(results))]
    if not values:
        return ()
    shown = modes.get(MODE_VIEWS[kind], 0)
    title = "Natural frequencies" if kind == runs.MODAL else "Buckling"
    name = "Natural frequencies" if kind == runs.MODAL else "Load factors"
    return (_modes_group(sid, kind, values, shown),
            Row(("table", sid, title), name, "csv", "result",
                tip=f"Show the {title} table in the bottom panel"))


def note_row(study, results=None):
    """What RESULTS lists while the current ``study`` has no results (R4.4), or while
    ``results``, those of one combination of its envelope, have none of its kind: why."""
    why = "" if results is None else runs.skip_note(results, study.kind)
    note = f"Skipped: {runs.reason(why, study.kind)}" if why else study.results_note
    return Row(("note", "results"), note, kind="note", tip=note)


# ---- the filter -------------------------------------------------------------------------------

def _matches(row, text):
    return row.kind not in ("heading", "note") and text in row.label.casefold()


def _filter(rows, text, opened):
    """``rows``, or those of them that match ``text`` or hold a row that does, each holding
    only those; the keys of the groups that hold a match are added to ``opened``."""
    kept = []
    for row in rows:
        if _matches(row, text):
            kept.append(row)
            continue
        children = row.children
        if isinstance(children, LazyRows):
            name = children.name
            keys = [key for key in children.keys if text in name(key).casefold()]
            under = children.only(keys) if keys else ()
        else:
            under = _filter(children, text, opened) if children else ()
        if under:
            opened.add(row.key)
            kept.append(replace(row, children=under))
    return tuple(kept)


def filter_section(rows, text):
    """Of ``rows``, a section of the list with no heading, those whose name holds ``text``,
    in any case, with the groups above them, which then hold only them, and a group that
    matches with its rows as they were: (rows, the keys of the groups to open)."""
    opened = set()
    return _filter(rows, text.casefold(), opened), opened


def nothing_matches(text):
    """The note the list shows when nothing matches the filter."""
    return Row(("note", "filter"), f"Nothing matches “{text}”.", kind="note")


def filtered(rows, text):
    """R6.2: of ``rows``, the Browser's whole list, those whose name holds ``text``, in any
    case (filter_section), and a heading only over a section with a match. Returns the rows
    and the keys of the groups to open while the filter stands. With nothing matching, one
    note row says so."""
    opened = set()
    sections, current = [], []
    for row in rows:
        if row.kind == "heading":
            sections.append(current)
            current = [row]
        else:
            current.append(row)
    sections.append(current)
    kept = []
    for section in sections:
        head = section[:1] if section and section[0].kind == "heading" else []
        found, more = filter_section(section[len(head):], text)
        if found:
            kept += [*head, *found]
            opened |= more
    if not kept:
        return (nothing_matches(text),), set()
    return tuple(kept), opened


def find(rows, selection):
    """Where every row of ``rows`` that stands for ``selection`` is: a path of indexes from
    the top for each, in the order they are listed."""
    found = []
    if selection is None:
        return found
    for index, row in enumerate(rows):
        if row.selects == selection:
            found.append((index,))
        children = row.children
        if isinstance(children, LazyRows):
            at = children.find(selection)
            if at is not None:
                found.append((index, at))
        elif children:
            found += [(index, *path) for path in find(children, selection)]
    return found


def path_of(rows, key):
    """Where the row of ``rows`` with ``key`` is: its path of indexes from the top, or None."""
    for index, row in enumerate(rows):
        if row.key == key:
            return (index,)
        children = row.children
        if isinstance(children, LazyRows):
            at = children.index_of(key)
            if at is not None:
                return (index, at)
        elif children:
            under = path_of(children, key)
            if under is not None:
                return (index, *under)
    return None


def description(row, selected=False):
    """What a screen reader says of ``row`` after its name: its right text, its second line
    and its state."""
    parts = [part for part in (row.count, row.subtitle) if part]
    if row.kind == "study":
        if row.current:
            parts.append("current study")
        else:
            parts.append(runs.STATE_NAMES[row.mark or runs.NOT_RUN])
    elif row.current:
        parts.append("in the 3D view" if row.kind == "result" else "current load case")
    if selected:
        parts.append("selected")
    return ", ".join(parts)


# ---- the selection ------------------------------------------------------------------------------

def row_selection(row):
    """What choosing ``row`` selects: its ``selects``, but for a row under Loads that stands
    for a load, the load itself, ("node_load", (load case, node)) or ("member_load", (load
    case, member)), which Properties lists for editing; None if it selects nothing."""
    if row.selects is not None and row.key[:2] in (("load", 1), ("load", 2)):
        return (("node_load", "member_load")[row.key[1] - 1], row.key[2])
    return row.selects


#: The selections of a load, and the node or member each is at.
LOAD_KINDS = {"node_load": "node", "member_load": "member"}


def base(selection):
    """What ``selection`` is at: a load's node or member, else the selection itself."""
    if selection is not None and selection[0] in LOAD_KINDS:
        return (LOAD_KINDS[selection[0]], selection[1][1])
    return selection


def exists(selection, project):
    """Whether what ``selection`` names is in ``project`` (R3.7). Properties also shows a
    study, ("study", its id), a result row, ("result", the row's key), and several things at
    once, ("many", (selections...)): those exist while the study does, and while each of
    the several is there."""
    if selection is None:
        return False
    kind, key = selection
    if kind == "self_weight":
        return SELF_WEIGHT_IS_A_LOAD and project.self_weight
    if kind == "design":
        return True
    if kind == "study":
        return key in project.studies
    if kind == "result":
        return (isinstance(key, tuple) and len(key) >= 2 and key[1] in project.studies
                and key[0] in ("result", "table", "mode", "modes"))
    if kind == "many":
        return (len(key) > 1 and all(item[0] in ("node", "member") and exists(item, project)
                                     for item in key))
    if kind in LOAD_KINDS:
        lid, at = key
        return lid in project.load_cases and at in getattr(project.load_cases[lid], f"{kind}s")
    held = {"node": project.nodes, "member": project.members, "section": project.sections,
            "material": project.materials, "load_case": project.load_cases,
            "combination": project.combinations}.get(kind, {})
    return key in held


def _members_using(selection, project):
    kind, key = selection
    attribute = "section" if kind == "section" else "material"
    return tuple(sorted(mid for mid, m in project.members.items()
                        if getattr(m, attribute) == key))


def highlight_of(selection, project):
    """What the 3D view marks for ``selection``: ("node", id), ("member", id), or for a
    section or material ("members", the ids of the members using it); None for nothing,
    Self-weight, a load case, a combination or the design code."""
    if not exists(selection, project):
        return None
    kind, key = selection
    if kind in ("node", "member"):
        return (kind, key)
    if kind in LOAD_KINDS:
        return base(selection)
    if kind == "many":
        ids = {item[1] for item in key if item[0] == "member"}
        return ("members", tuple(sorted(ids))) if ids and len(ids) == len(key) else None
    if kind in ("section", "material"):
        return ("members", _members_using(selection, project))
    return None


def selected_text(selection, project):
    """What the status bar says is selected: "1 node selected", "1 member selected" or "N
    members selected" for a section's or material's users, or for several picked at once;
    "Wind selected" for a load case or a combination, and "Design selected"; "" for nothing,
    Self-weight, a study or a result, or a section or material no member uses."""
    if selection == ("design", None):
        return "Design selected"
    if selection is not None and selection[0] == "many" and exists(selection, project):
        kinds = {kind for kind, _ in selection[1]}
        word = kinds.pop() if len(kinds) == 1 else "item"
        return f"{counted(len(selection[1]), word)} selected"
    named = _named(selection, project)
    if named is not None:
        return f"{named.name} selected"
    mark = highlight_of(selection, project)
    if mark is None:
        return ""
    if mark[0] == "members":
        return f"{counted(len(mark[1]), 'member')} selected" if mark[1] else ""
    return f"1 {mark[0]} selected"


def _named(selection, project):
    """The load case or the combination that ``selection`` is, or None."""
    kind, key = selection or (None, None)
    return {"load_case": project.load_cases, "combination": project.combinations}.get(
        kind, {}).get(key)


def head_of(selection, project):
    """How Properties heads ``selection``: (icon, title, subtitle), or None if it isn't in
    ``project`` (R3.6)."""
    if not exists(selection, project):
        return None
    kind, key = selection
    if kind == "load_case":
        case = project.load_cases[key]
        return ("load", case.name, f"Load case · {case_text(case)}")
    if kind == "combination":
        c = project.combinations[key]
        return ("combo", c.name, f"Combination · {c.purpose}")
    if kind == "design":
        code = project.design.code
        return ("design", "Design", f"{CODES[code].short} · steel members" if code else
                "The code that steel members are checked to")
    if kind == "node_load":
        return ("load", f"Node {key[1]}", "Point load")
    if kind == "member_load":
        return ("crowd", f"Member {key[1]}",
                f"Uniform load · {length_text(project.member_length(key[1]))}")
    if kind == "node":
        return ("pickNode", f"Node {key}",
                f"At ({', '.join(units.fmt_display('length', v) for v in project.nodes[key])}) "
                f"{units.unit('length')}")
    if kind == "member":
        m = project.members[key]
        return ("member", f"Member {key}", f"Node {m.start} to {m.end} · "
                f"{length_text(project.member_length(key))} · {m.section}")
    if kind in ("section", "material"):
        users = counted(len(_members_using(selection, project)), "member")
        if kind == "section":
            section = project.sections[key]
            return (section_icon(section), key, f"Section · {section.size_text()} · {users}")
        modulus = units.fmt_display("modulus", project.materials[key].E)
        return ("material", key, f"Material · E {modulus} {units.unit('modulus')} · {users}")
    return ("weight", "Self-weight", SELF_WEIGHT)
