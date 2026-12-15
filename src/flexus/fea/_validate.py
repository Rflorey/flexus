"""Checks on the numbers that define materials and sections."""

import math


def positive(name, value):
    if not (value > 0 and math.isfinite(value)):
        raise ValueError(f"{name} must be a positive number, got {value!r}")
