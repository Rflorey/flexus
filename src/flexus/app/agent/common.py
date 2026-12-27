"""What the tools share: the refusal they raise, how they describe a schema, and how they
keep a result small."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .. import tables

__all__ = ["LIMIT", "SPECS", "Tool", "ToolError", "fit", "key_list", "obj", "page",
           "row_key", "with_images"]

#: The most characters a result may take as JSON.
LIMIT = 20_000
#: The room a page of rows leaves for the rest of its result.
PAGE_ROOM = 16_000
#: The most pictures a result may carry, and the base64 characters of them all: the window's
#: link takes messages of 4 MB (link.MAX_MESSAGE).
MOST_IMAGES, MOST_IMAGE_CHARS = 4, 3_000_000
#: The input tables, by name.
SPECS = {spec.name: spec for spec in tables.SPECS}
#: The tables whose keys are numbers; Sections' and Materials' are names.
NUMBERED = frozenset(SPECS) - {"sections", "materials"}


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


def row_key(spec, value):
    """``value`` as a key of ``spec``'s table: a number, or a name."""
    if spec.name not in NUMBERED:
        return str(value)
    try:
        number = float(value)
        if number.is_integer():
            return int(number)
    except (ValueError, OverflowError):
        pass
    raise ToolError(spec.missing.format(value))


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


def size(value):
    return len(json.dumps(value))


def page(rows, offset, limit):
    """The rows from ``offset``, at most ``limit`` of them and no more than fit a result."""
    taken, used = [], 0
    for row in rows[offset:offset + limit]:
        used += size(row) + 2
        if taken and used > PAGE_ROOM:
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
