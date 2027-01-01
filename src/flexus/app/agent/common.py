"""What the tools share: the refusal they raise, how they describe a schema, and how they
keep a result small."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .. import tables

__all__ = ["FIND", "LIMIT", "SPECS", "Tool", "ToolError", "case_named", "fit", "key_list",
           "number_of", "obj", "page", "row_key", "shown_keys", "size", "with_images"]

#: The most characters a result may take as JSON.
LIMIT = 20_000
#: The room a page of rows leaves for the rest of its result.
PAGE_ROOM = 16_000
#: The most pictures a result may carry, and the base64 characters of them all: the window's
#: link takes messages of 4 MB (link.MAX_MESSAGE).
MOST_IMAGES, MOST_IMAGE_CHARS = 4, 3_000_000
#: The input tables, by name. The design code, a table of one row, has a tool of its own
#: (agent.designing).
SPECS = {spec.name: spec for spec in (*tables.SPECS, *tables.LOAD_SPECS, *tables.DESIGN_SPECS)
         if spec.name != "design"}
#: How a load case or a combination is found by what a tool calls it: its name, or its number.
FIND = {"load_cases": tables.find_case, "combinations": tables.find_combination}
#: The tables whose keys are numbers; the others' are names.
NUMBERED = frozenset(SPECS) - {"sections", "materials", *FIND}


class ToolError(ValueError):
    """Why a tool did nothing, in a plain sentence."""


@dataclass(frozen=True)
class Tool:
    """One tool: its ``name``, the ``description`` a language model reads, the JSON Schema of
    its arguments, the ``handler`` that takes them as a dict and returns JSON-able output, and
    its ``kind``: "read", "edit", "run" or "file"."""

    name: str
    description: str
    input_schema: dict
    handler: Any
    kind: str


def obj(required=(), **properties):
    """The schema of an object with these ``properties`` and no others."""
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return schema


def case_named(spec, project, name):
    """The id of the load case that ``name``, a tool's load_case, says the rows of ``spec``'s
    table are in: the only one there is, for None."""
    if not isinstance(spec, tables.LoadsSpec):
        raise ToolError("load_case is for node_loads and member_loads alone.")
    try:
        return tables.find_case(project, name)
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def number_of(value):
    """``value`` as a number of a node or member, 3 for "3" or 3.0, or as it is if it's none."""
    try:
        number = float(value)
        return int(number) if number.is_integer() else value
    except (ValueError, OverflowError):
        return value


def row_key(spec, project, value, case=None):
    """The key of the row of ``spec``'s table in ``project`` that ``value`` names: by its
    number, or its name; a load case or a combination by either; a load by its node or member,
    in the load case that ``case`` names (case_named)."""
    key = number_of(value) if spec.name in NUMBERED else str(value)
    if case is not None or isinstance(spec, tables.LoadsSpec):
        key = (case_named(spec, project, case), key)
    elif spec.name in FIND:
        if not key.strip():
            raise ToolError(f"Say which {spec.noun}, by its name or number.")
        key = FIND[spec.name](project, value)
    if not spec.has(project, key):
        raise ToolError(spec.lacks(project, key))
    return key


def key_list(keys):
    """``keys`` for a result: as they are, or past a few hundred numbers, as ranges
    [first, last] of numbers that follow each other."""
    keys = list(keys)
    if len(keys) <= 500 or not all(isinstance(key, int) for key in keys):
        return keys
    ranges = []
    for key in keys:
        if ranges and key == ranges[-1][1] + 1:
            ranges[-1][1] = key
        else:
            ranges.append([key, key])
    return {"count": len(keys), "ranges": ranges}


def shown_keys(spec, project, keys):
    """The rows ``keys`` of ``spec``'s table in ``project`` for a result (key_list): load cases
    and combinations by name, and loads by their nodes or members, for each load case if there
    are several."""
    if spec.name in FIND:
        return [getattr(project, spec.name)[key].name for key in keys]
    if not isinstance(spec, tables.LoadsSpec):
        return key_list(keys)
    by_case = {}
    for lid, number in keys:
        by_case.setdefault(project.load_cases[lid].name, []).append(number)
    if len(project.load_cases) > 1:
        return {name: key_list(numbers) for name, numbers in by_case.items()}
    return key_list([number for _, number in keys])


def size(value):
    """How many characters ``value`` takes as JSON."""
    return len(json.dumps(value))


def page(rows, offset, limit, room=PAGE_ROOM):
    """The rows from ``offset``, at most ``limit`` of them and no more than fit in ``room``
    characters of a result."""
    taken, used = [], 0
    for row in rows[offset:offset + limit]:
        used += size(row) + 2
        if taken and used > room:
            break
        taken.append(row)
    return taken


def fit(result):
    """``result``, cut until it is within LIMIT characters: long texts first, then the longest
    list, by halves. A result that was cut says so, under "cut"."""
    if size(result) <= LIMIT:
        return result
    result = json.loads(json.dumps(result))

    def walk(item, parent, key, lists):
        if isinstance(item, str) and len(item) > 1000:
            parent[key] = item[:1000] + "..."
        elif isinstance(item, list):
            lists.append(item)
        for k, value in (item.items() if isinstance(item, dict) else
                         enumerate(item) if isinstance(item, list) else ()):
            walk(value, item, k, lists)

    result["cut"] = "This result was too long, so parts of it were left out."
    while size(result) > LIMIT:
        lists = []
        walk(result, None, None, lists)
        longest = max((x for x in lists if len(x) > 1), key=size, default=None)
        if longest is None:
            return {"error": "The result is too long to return."}
        del longest[len(longest) // 2:]
    return result


def with_images(result):
    """``result`` cut to fit (fit), its "images", each {"media_type", "data": base64}, kept
    whole beside it: at most MOST_IMAGES and MOST_IMAGE_CHARS, saying if some were left
    out."""
    images = result.pop("images", None)
    if images is None:
        return fit(result)
    kept, used = [], 0
    for image in images[:MOST_IMAGES]:
        used += len(image["data"])
        if used > MOST_IMAGE_CHARS:
            break
        kept.append(image)
    if len(kept) < len(images):
        result["images_left_out"] = (f"{len(images) - len(kept)} of {len(images)} pictures "
                                     "were too large to send together: ask for fewer at a "
                                     "time.")
    result = fit(result)
    if "error" not in result:
        result["images"] = kept
    return result
