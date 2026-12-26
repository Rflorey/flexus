"""A small validator for the part of JSON Schema the tools' inputs use.

It knows type (a name or a list of names), properties, required, additionalProperties (False,
or a schema for the others), enum, items, minItems, maxItems, minimum, maximum and oneOf.
A number must be finite, and True and False are booleans only, never numbers. An error names
where it is, as ``rows[3].x: must be a number``.
"""

from __future__ import annotations

import math

__all__ = ["SchemaError", "validate"]

_WORDS = {"object": "an object", "array": "a list", "string": "text", "number": "a number",
          "integer": "a whole number", "boolean": "true or false", "null": "null"}


class SchemaError(ValueError):
    """Arguments that don't fit a tool's input schema."""


def validate(value, schema, path=""):
    """Raise SchemaError if ``value`` doesn't fit ``schema``. ``path`` names the value."""
    if "oneOf" in schema:
        _one_of(value, schema["oneOf"], path)
        return
    kinds = schema.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        if not any(_is(value, kind) for kind in kinds):
            if isinstance(value, float) and not math.isfinite(value):
                raise _error(path, "must be a finite number")
            raise _error(path, f"must be {' or '.join(_WORDS[kind] for kind in kinds)}")
    if "enum" in schema and value not in schema["enum"]:
        choices = ", ".join(repr(choice) for choice in schema["enum"])
        raise _error(path, f"must be one of {choices}, not {value!r}")
    if _is(value, "number"):
        if "minimum" in schema and value < schema["minimum"]:
            raise _error(path, f"must be {schema['minimum']} or more")
        if "maximum" in schema and value > schema["maximum"]:
            raise _error(path, f"must be {schema['maximum']} or less")
    if isinstance(value, dict):
        _object(value, schema, path)
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            raise _error(path, f"needs at least {schema['minItems']} item(s)")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            raise _error(path, f"takes at most {schema['maxItems']} items, not {len(value)}")
        if "items" in schema:
            for index, item in enumerate(value):
                validate(item, schema["items"], f"{path}[{index}]")


def _object(value, schema, path):
    properties = schema.get("properties", {})
    for name in schema.get("required", ()):
        if name not in value:
            raise _error(_join(path, name), "is required")
    others = schema.get("additionalProperties", True)
    for name, item in value.items():
        if name in properties:
            validate(item, properties[name], _join(path, name))
        elif others is False:
            known = ", ".join(properties) or "none"
            raise _error(_join(path, name), f"isn't an argument here (known: {known})")
        elif isinstance(others, dict):
            validate(item, others, _join(path, name))


def _one_of(value, schemas, path):
    errors = []
    for schema in schemas:
        try:
            validate(value, schema, path)
            return
        except SchemaError as exc:
            errors.append(exc)
    # The error of the alternative whose type the value has says the most.
    for schema, error in zip(schemas, errors, strict=True):
        if "type" in schema and _is(value, schema["type"]):
            raise error
    kinds = " or ".join(_WORDS[schema["type"]] for schema in schemas)
    raise _error(path, f"must be {kinds}")


def _is(value, kind):
    if kind == "object":
        return isinstance(value, dict)
    if kind == "array":
        return isinstance(value, list)
    if kind == "string":
        return isinstance(value, str)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "null":
        return value is None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        number = float(value)
    except OverflowError:  # a whole number too big for a float
        return False
    return math.isfinite(number) and (kind == "number" or number.is_integer())


def _join(path, name):
    return f"{path}.{name}" if path else str(name)


def _error(path, message):
    return SchemaError(f"{path or 'arguments'}: {message}")
