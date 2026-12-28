"""Flexus's own project file: JSON in SI base units (m, N, Pa, kg), with member roll in
degrees, as the desktop app saves it.

Files saved by frame3d (format "frame3d-project") still open, and save again as Flexus
projects. A file that isn't a project, is damaged, or was saved by a newer Flexus is
refused with a ProjectError that says why.

Versions: 1, frame3d's; 2 added the studies; 3 the project's display units; 4 the section
shapes of flexus.core.sections (I, channel, tee, angle, box and custom outline), each saved as
its sizes, a custom outline's "rings" as a list of [y, z] corners per ring, and a section's
catalogue "size" ("IPE 300"). A Flexus that reads only version 3 would refuse those shapes, so
every file is version 4 now; earlier versions open as they always did.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, fields
from pathlib import Path

from ..core.units import DEFAULT, Units
from ..core.model.project import (MaterialDef, MemberDef, MemberLoad, NodeLoad, Project,
                                  ProjectError, SectionDef, Settings, StudyDef)
from .files import write_atomically

FILE_FORMAT = "flexus-project"
#: Format IDs of earlier versions, whose files still open: frame3d 0.2 wrote this one.
OLD_FILE_FORMATS = ("frame3d-project",)
FILE_VERSION = 4
#: Study ids stay under what a Qt signal of ints carries, with room for the next one.
MAX_STUDY_ID = 2**31 - 1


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
        "materials": [{"name": k, **asdict(v)} for k, v in project.materials.items()],
        "sections": [{"name": k, "shape": v.shape, **v.params,
                      **({"size": v.size} if v.size else {})}
                     for k, v in project.sections.items()],
        "nodes": [{"id": k, "x": x, "y": y, "z": z} for k, (x, y, z) in project.nodes.items()],
        "members": [{"id": k, **asdict(v)} for k, v in project.members.items()],
        "supports": [{"node": k, "restrain": list(v)} for k, v in project.supports.items()],
        "node_loads": [{"node": k, **asdict(v)} for k, v in project.node_loads.items()],
        "member_loads": [{"member": k, **asdict(v)} for k, v in project.member_loads.items()],
        "studies": [_study_to_dict(k, v) for k, v in studies.items()],
    }


def _study_to_dict(sid, study):
    """A study as the file keeps it: its id, name, kind and elements per member, and the
    number of modes only for the kind that uses it."""
    item = {"id": sid, "name": study.name, "kind": study.kind,
            "elements_per_member": study.elements_per_member}
    if study.kind == "modal":
        item["modes"] = study.modes
    elif study.kind == "buckling":
        item["buckling_modes"] = study.buckling_modes
    return item


def _study_from_dict(item, settings):
    """(id, StudyDef) from a file's study, checked; values it leaves out are the settings'."""
    if not isinstance(item, dict):
        raise ProjectError("A study must be an object with an id, name and kind.")
    sid = item["id"]
    if isinstance(sid, bool) or not isinstance(sid, int) or not 1 <= sid < MAX_STUDY_ID:
        raise ProjectError(f"A study's id must be a whole number, 1 or more, and under "
                           f"{MAX_STUDY_ID:,}.")
    study = StudyDef(item["name"], item["kind"],
                     item.get("elements_per_member", settings.elements_per_member),
                     item.get("modes", settings.modes),
                     item.get("buckling_modes", settings.buckling_modes))
    study.check()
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
            project.add_material(item.pop("name"), MaterialDef(**item))
        for item in data.get("sections", []):
            item = dict(item)
            name, shape, size = item.pop("name"), item.pop("shape"), item.pop("size", None)
            params = {k: v for k, v in item.items() if v is not None}
            project.add_section(name, SectionDef(shape, params, size=size))
        # Nodes and members go in together, so a large file loads in a moment: one at a
        # time, each would be compared with all those before it.
        project.add_nodes((item["id"], (item["x"], item["y"], item["z"]))
                          for item in data.get("nodes", []))
        project.add_members((item.pop("id"), MemberDef(**item))
                            for item in map(dict, data.get("members", [])))
        for item in data.get("supports", []):
            project.add_support(item["node"], item["restrain"])
        for item in data.get("node_loads", []):
            item = dict(item)
            project.add_node_load(item.pop("node"), NodeLoad(**item))
        for item in data.get("member_loads", []):
            item = dict(item)
            project.add_member_load(item.pop("member"), MemberLoad(**item))
        for item in data.get("studies", []):
            sid, study = _study_from_dict(item, project.settings)
            if sid in project.studies:
                raise ProjectError(f"Two studies have the id {sid}.")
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
