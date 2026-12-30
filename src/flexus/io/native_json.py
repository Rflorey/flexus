"""Flexus's own project file: JSON in SI base units (m, N, Pa, kg), with member roll in
degrees, as the desktop app saves it.

Files saved by frame3d (format "frame3d-project") still open, and save again as Flexus
projects. A file that isn't a project, is damaged, or was saved by a newer Flexus is
refused with a ProjectError that says why.

Versions: 1, frame3d's; 2 added the studies; 3 the project's display units; 4 the section
shapes of flexus.core.sections (I, channel, tee, angle, box and custom outline), each saved as
its sizes, a custom outline's "rings" as a list of [y, z] corners per ring, and a section's
catalogue "size" ("IPE 300"); 5 the load cases, each with its own loads and whether it includes
the members' own weight, the combinations of them, and the loads that a study applies; 6 what
the members are designed to: the design code with its factors and methods ("design"), what was
typed of a member's buckling lengths ("member_design"), a material's steel "grade" or its own
"strengths", and how a section is "made". Each is there only if it was chosen or typed.

Every file is version 6 now. One before version 5 opens as a project with one load case, "Load
case 1", that holds its loads and its self-weight, so it gives the results it always did. One
before version 6 opens with no design code, grades or typed lengths.

A load case, a combination, a study or a part of the design that has a key other than those
written here is refused: a misspelt one would change the loads, or a check, without a word.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, fields
from pathlib import Path

from ..core.combinations import CODES, Options
from ..core.model.common import listed
from ..core.model.design import Design, MemberDesign
from ..core.model.loads import CATEGORIES, KINDS
from ..core.model.project import (Combination, LoadCase, MaterialDef, MemberDef, MemberLoad,
                                  NodeLoad, Project, ProjectError, SectionDef, Settings,
                                  StudyDef, StudyLoads)
from ..core.units import DEFAULT, Units
from .files import write_atomically

FILE_FORMAT = "flexus-project"
#: Format IDs of earlier versions, whose files still open: frame3d 0.2 wrote this one.
OLD_FILE_FORMATS = ("frame3d-project",)
FILE_VERSION = 6
#: The ids of studies, load cases and combinations stay under what a Qt signal of ints carries,
#: with room for the next one.
MAX_ID = 2**31 - 1
#: What a file's strength of a material has: the thickness of the parts it goes up to, None for
#: any, and the strengths (MaterialDef.strengths).
STRENGTH = ("thickness", "fy", "fu")


def to_dict(project):
    """The project as the JSON document its file holds. A project that has no studies yet is
    written with the three that opening it makes (Project.ensure_studies)."""
    studies = project.studies
    if not studies:
        stand_in = Project(settings=project.settings)
        stand_in.ensure_studies()
        studies = stand_in.studies
    return {
        "format": FILE_FORMAT,
        "version": FILE_VERSION,
        "title": project.title,
        "base_units": "SI: m, N, Pa, kg; member roll in degrees",
        "units": project.units.to_json(),
        "settings": asdict(project.settings),
        **({"design": asdict(project.design)} if project.design != Design() else {}),
        "materials": [_material_to_dict(k, v) for k, v in project.materials.items()],
        "sections": [{"name": k, "shape": v.shape, **v.params,
                      **({"size": v.size} if v.size else {}),
                      **({"made": v.made} if v.made else {})}
                     for k, v in project.sections.items()],
        "nodes": [{"id": k, "x": x, "y": y, "z": z} for k, (x, y, z) in project.nodes.items()],
        "members": [{"id": k, **asdict(v)} for k, v in project.members.items()],
        **({"member_design": [{"member": k, **v.typed}
                              for k, v in project.member_design.items()]}
           if project.member_design else {}),
        "supports": [{"node": k, "restrain": list(v)} for k, v in project.supports.items()],
        "load_cases": [_load_case_to_dict(k, v) for k, v in project.load_cases.items()],
        "combinations": [_combination_to_dict(k, v) for k, v in project.combinations.items()],
        **({"generated_with": asdict(project.generated_with)} if project.generated_with else {}),
        "studies": [_study_to_dict(k, v) for k, v in studies.items()],
    }


def _material_to_dict(name, material):
    """A material as the file keeps it: its grade and its own strengths only if it has them."""
    item = {"name": name, "E": material.E, "nu": material.nu, "rho": material.rho}
    if material.grade:
        item["grade"] = material.grade
    if material.strengths:
        item["strengths"] = [dict(zip(STRENGTH, band, strict=True))
                             for band in material.strengths]
    return item


def _load_case_to_dict(lid, case):
    """A load case as the file keeps it: its category and psi factors only if it has them."""
    return {"id": lid, "name": case.name, "kind": case.kind, "self_weight": case.self_weight,
            **({"category": case.category} if case.category else {}),
            **({"psi": list(case.psi)} if case.psi else {}),
            "node_loads": [{"node": k, **asdict(v)} for k, v in case.node_loads.items()],
            "member_loads": [{"member": k, **asdict(v)} for k, v in case.member_loads.items()]}


def _combination_to_dict(cid, c):
    """A combination as the file keeps it: which code's it is, and what sets it apart there,
    only for a generated one."""
    item = {"id": cid, "name": c.name, "purpose": c.purpose,
            "factors": [{"case": k, "factor": v} for k, v in c.factors.items()]}
    if c.generated:
        item.update(code=c.code, rule=c.rule, leads=list(c.leads), without=list(c.without),
                    note=c.note)
    return item


def _study_to_dict(sid, study):
    """A study as the file keeps it: its id, name, kind and elements per member, the number of
    modes only for the kind that uses it, and the loads it applies, unless it takes none."""
    item = {"id": sid, "name": study.name, "kind": study.kind,
            "elements_per_member": study.elements_per_member}
    if study.kind == "modal":
        item["modes"] = study.modes
    elif study.kind == "buckling":
        item["buckling_modes"] = study.buckling_modes
    if study.kind != "modal":
        what, key = study.loads.what, study.loads.key
        item["loads"] = "all" if what == "all" else {what: key}
    return item


def _id(value, what, many, taken):
    """``value`` as the id of a file's study, load case or combination: ``what`` it is of, and
    the word for ``many``. ``taken`` are the ids of those before it."""
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value < MAX_ID:
        raise ProjectError(f"A {what}'s id must be a whole number, 1 or more, and under "
                           f"{MAX_ID:,}.")
    if value in taken:
        raise ProjectError(f"Two {many} have the id {value}.")
    return value


def _check_keys(item, what, known):
    """Check that ``item``, a part of a file that is called ``what``, has no keys but those
    ``known``."""
    if not isinstance(item, dict):
        raise ProjectError(f"{what} must be an object, not {item!r}.")
    odd = [repr(key) for key in item if key not in known]
    if odd:
        raise ProjectError(f"{what} has {listed(odd)}, which Flexus doesn't know.")


def _material(item):
    """The MaterialDef of a file's material, whose name is taken out."""
    item = dict(item)
    if "strengths" in item:
        bands = []
        for band in item["strengths"]:
            _check_keys(band, "A strength of a material", STRENGTH)
            bands.append(tuple(band[key] for key in STRENGTH))
        item["strengths"] = tuple(bands)
    return MaterialDef(**item)


def _add_design(project, data):
    """Give ``project``, whose members are in, what a file says of their design."""
    if "design" in data:
        _check_keys(data["design"], "The design", [f.name for f in fields(Design)])
        project.set_design(Design(**data["design"]))
    known = [f.name for f in fields(MemberDesign)]
    for item in data.get("member_design", []):
        item = dict(item)
        mid = item.pop("member")
        _check_keys(item, f"The member design of member {mid}", known)
        if mid in project.member_design:
            raise ProjectError(f"Member {mid} is in the member design twice.")
        project.set_member_design(mid, MemberDesign(**item))


def _add_load_cases(project, items):
    """Give ``project``, whose nodes and members are in, the load cases of a file."""
    cases = {}
    for item in items:
        lid = _id(item["id"], "load case", "load cases", cases)
        name, kind, category = item["name"], item["kind"], item.get("category") or ""
        _check_keys(item, f"Load case {name!r}", ("id", "name", "kind", "self_weight", "category",
                                                  "psi", "node_loads", "member_loads"))
        weight, psi = item.get("self_weight", False), item.get("psi")
        if not isinstance(weight, bool):
            raise ProjectError(f"The self_weight of load case {name!r} must be true or false, "
                               f"not {weight!r}.")
        if category and kind in KINDS and category not in CATEGORIES.get(kind, {}):
            raise ProjectError(f"Load case {name!r} can't have the category {category!r}.")
        case = LoadCase(name, kind, weight, category, None if psi is None else tuple(psi))
        cases[lid] = (case, item)
    if not cases:
        raise ProjectError("The project has no load cases.")
    project.load_cases = {}
    for lid, (case, item) in cases.items():
        project.add_load_case(case, lid)
        _add_loads(project, item, lid)
    project.current_case = next(iter(cases))


def _add_loads(project, data, lid):
    """Put the loads that ``data`` lists, a load case's or an old file's, in load case ``lid``."""
    for item in data.get("node_loads", []):
        item = dict(item)
        project.add_node_load(item.pop("node"), NodeLoad(**item), lid)
    for item in data.get("member_loads", []):
        item = dict(item)
        project.add_member_load(item.pop("member"), MemberLoad(**item), lid)


def _add_combinations(project, items):
    for item in items:
        cid = _id(item["id"], "combination", "combinations", project.combinations)
        name, code = item["name"], item.get("code") or ""
        _check_keys(item, f"Combination {name!r}", ("id", "name", "purpose", "factors", "code",
                                                    "rule", "leads", "without", "note"))
        factors = {f["case"]: f["factor"] for f in item["factors"]}
        if len(factors) < len(item["factors"]):
            raise ProjectError(f"Combination {name!r} has two factors for one load case.")
        if code and code not in CODES:
            raise ProjectError(f"The code of combination {name!r} must be one of "
                               f"{', '.join(CODES)}, not {code!r}.")
        origin = (code, str(item.get("rule", "")), tuple(item.get("leads", ())),
                  tuple(item.get("without", ())), str(item.get("note", ""))) if code else ()
        project.add_combination(Combination(name, item["purpose"], factors, *origin), cid)


def _study_loads(value):
    """The StudyLoads a file's study has: "all", or an object such as {"combination": 3}."""
    if value == "all":
        return StudyLoads()
    if not isinstance(value, dict) or len(value) != 1:
        raise ProjectError("A study's loads must be \"all\", or one load case, combination or "
                           "envelope.")
    return StudyLoads(*next(iter(value.items())))


def _study_from_dict(item, project, version):
    """(id, StudyDef) from the study of a file of ``version``, checked; values it leaves out are
    the settings'."""
    if not isinstance(item, dict):
        raise ProjectError("A study must be an object with an id, name and kind.")
    if version >= 5:  # an earlier Flexus didn't mind
        _check_keys(item, f"Study {item['name']!r}", ("id", "name", "kind", "elements_per_member",
                                                      "modes", "buckling_modes", "loads"))
    settings = project.settings
    sid = _id(item["id"], "study", "studies", project.studies)
    study = StudyDef(item["name"], item["kind"],
                     item.get("elements_per_member", settings.elements_per_member),
                     item.get("modes", settings.modes),
                     item.get("buckling_modes", settings.buckling_modes),
                     _study_loads(item.get("loads", "all")))
    study.check()
    project.check_study_loads(study.loads)
    return sid, study


def from_dict(data):
    """A checked Project from the JSON document a project file holds."""
    if not isinstance(data, dict) or data.get("format") not in (FILE_FORMAT, *OLD_FILE_FORMATS):
        raise ProjectError("This file isn't a Flexus project.")
    version = data.get("version")
    if not isinstance(version, int) or version > FILE_VERSION:
        raise ProjectError("This project was saved by a newer version of Flexus. "
                           "Update Flexus to open it.")
    try:
        project = Project(title=str(data.get("title") or "Untitled"))
        known = {f.name for f in fields(Settings)}
        project.settings = Settings(**{k: v for k, v in data.get("settings", {}).items()
                                       if k in known})
        project.settings.check()
        if version >= 3:  # earlier files have a note on their units, and show SI · kN, m
            project.units = Units.from_json(data.get("units", DEFAULT.name))
        for item in data.get("materials", []):
            item = dict(item)
            project.add_material(item.pop("name"), _material(item))
        for item in data.get("sections", []):
            item = dict(item)
            name, shape = item.pop("name"), item.pop("shape")
            size, made = item.pop("size", None), item.pop("made", None)
            params = {k: v for k, v in item.items() if v is not None}
            project.add_section(name, SectionDef(shape, params, size=size, made=made))
        # Nodes and members go in together, so a large file loads in a moment: one at a
        # time, each would be compared with all those before it.
        project.add_nodes((item["id"], (item["x"], item["y"], item["z"]))
                          for item in data.get("nodes", []))
        project.add_members((item.pop("id"), MemberDef(**item))
                            for item in map(dict, data.get("members", [])))
        for item in data.get("supports", []):
            project.add_support(item["node"], item["restrain"])
        if version >= 6:
            _add_design(project, data)
        if version >= 5:
            _add_load_cases(project, data["load_cases"])
            _add_combinations(project, data.get("combinations", []))
            if data.get("generated_with"):
                project.generated_with = Options(**data["generated_with"])
                project.generated_with.check()
        else:
            _add_loads(project, data, project.current_case)
            project.self_weight = bool(data.get("settings", {}).get("self_weight"))
        for item in data.get("studies", []):
            sid, study = _study_from_dict(item, project, version)
            if any(s.kind == study.kind and s.name.casefold() == study.name.casefold()
                   for s in project.studies.values()):
                raise ProjectError(f"Two {study.kind} studies are called {study.name!r}.")
            project.studies[sid] = study
        project.ensure_studies()
    except ProjectError as exc:
        raise ProjectError(f"The project file has a problem: {exc}") from None
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError,
            RecursionError) as exc:
        # OverflowError: a whole number too big for a float. RecursionError: a value nested
        # deeper than Python can turn into text, which Python 3.15's json can read.
        raise ProjectError(f"The project file is damaged or incomplete ({exc}).") from None
    return project


def save(project, path):
    """Write the project to a file, in one step: if that fails, a file already there is
    left as it was."""
    text = json.dumps(to_dict(project), indent=2)
    # The line endings of a text file on this system, as saving has always written them
    write_atomically(path, text.replace("\n", os.linesep).encode("utf-8"))


def load(path):
    """Read a project file. Raises OSError if it can't be read, and ProjectError, saying
    why, if it isn't a usable project (the module docstring says what that covers)."""
    raw = Path(path).read_bytes()
    try:
        # utf-8-sig: a byte-order mark, which PowerShell writes, is fine
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        # Not UTF-8 or not JSON (both ValueErrors), a number of more than 4300 digits, or
        # nesting deeper than the json module reads
        raise ProjectError("This file isn't a Flexus project.") from None
    return from_dict(data)
