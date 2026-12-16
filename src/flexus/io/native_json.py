"""Flexus's own project file: JSON in SI base units (m, N, Pa, kg), with member roll in
degrees, as the desktop app saves it.

Files saved by frame3d (format "frame3d-project") still open, and save again as Flexus
projects. A file that isn't a project, is damaged, or was saved by a newer Flexus is
refused with a ProjectError that says why.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, fields
from pathlib import Path

from ..core.model.project import (MaterialDef, MemberDef, MemberLoad, NodeLoad, Project,
                                  ProjectError, SectionDef, Settings)
from .files import write_atomically

FILE_FORMAT = "flexus-project"
#: Format IDs of earlier versions, whose files still open: frame3d 0.2 wrote this one.
OLD_FILE_FORMATS = ("frame3d-project",)
FILE_VERSION = 1


def to_dict(project):
    """The project as the JSON document its file holds."""
    return {
        "format": FILE_FORMAT,
        "version": FILE_VERSION,
        "title": project.title,
        "units": "SI: m, N, Pa, kg; member roll in degrees",
        "settings": asdict(project.settings),
        "materials": [{"name": k, **asdict(v)} for k, v in project.materials.items()],
        "sections": [{"name": k, "shape": v.shape, **v.params}
                     for k, v in project.sections.items()],
        "nodes": [{"id": k, "x": x, "y": y, "z": z} for k, (x, y, z) in project.nodes.items()],
        "members": [{"id": k, **asdict(v)} for k, v in project.members.items()],
        "supports": [{"node": k, "restrain": list(v)} for k, v in project.supports.items()],
        "node_loads": [{"node": k, **asdict(v)} for k, v in project.node_loads.items()],
        "member_loads": [{"member": k, **asdict(v)} for k, v in project.member_loads.items()],
    }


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
        for item in data.get("materials", []):
            item = dict(item)
            project.add_material(item.pop("name"), MaterialDef(**item))
        for item in data.get("sections", []):
            item = dict(item)
            name, shape = item.pop("name"), item.pop("shape")
            params = {k: v for k, v in item.items() if v is not None}
            project.add_section(name, SectionDef(shape, params))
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
