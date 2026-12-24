"""Display units for the desktop app, and standard gravity.

A project stores every value in SI base units (m, N, Pa, kg, rad), except member roll
angles, which are in degrees. The app shows and accepts the engineering units below,
converting at the edges of the UI.
"""

from __future__ import annotations

import math

#: Standard gravity (m/s²), which turns a mass into its weight.
GRAVITY = 9.80665

#: Quantity -> (unit label, size of one display unit in SI base units).
UNITS = {
    "length": ("m", 1.0),
    "dim": ("mm", 1e-3),
    "area": ("mm²", 1e-6),
    "inertia": ("×10⁶ mm⁴", 1e-6),  # as in metric section tables: 8356 cm⁴ is 83.56
    "force": ("kN", 1e3),
    "moment": ("kN·m", 1e3),
    "line_load": ("kN/m", 1e3),
    "modulus": ("GPa", 1e9),
    "density": ("kg/m³", 1.0),
    "disp": ("mm", 1e-3),
    "rotation": ("rad", 1.0),
    "stress": ("MPa", 1e6),
}


def unit(quantity):
    return UNITS[quantity][0]


def to_display(quantity, value):
    return value / UNITS[quantity][1]


def to_si(quantity, value):
    return value * UNITS[quantity][1]


def fmt(value, digits=4):
    """A readable number with about ``digits`` significant figures.

    Plain decimals between 0.001 and ten million, scientific notation outside
    that range, and an em dash for missing or non-finite values.
    """
    if value is None:
        return "—"
    value = float(value)
    if not math.isfinite(value):
        return "—"
    if value == 0:
        return "0"
    size = abs(value)
    if 1e-3 <= size < 1e7:
        decimals = max(0, digits - 1 - math.floor(math.log10(size)))
        text = f"{value:.{decimals}f}"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return "0" if text == "-0" else text
    return f"{value:.{digits - 1}e}"


def fmt_display(quantity, value, digits=4):
    return fmt(None if value is None else to_display(quantity, value), digits)


def field_text(value):
    """Full-precision text for an input box, so re-saving an unchanged form changes nothing."""
    if value is None:
        return ""
    return f"{float(value):.10g}"


#: The no-break, thin and narrow no-break spaces, read as the space they look like.
_SPACES = {0xA0: " ", 0x2009: " ", 0x202F: " "}


def parse(text, what, default=None):
    """Read a number typed by the person, with an error message that names the box."""
    # The minus sign and the spaces that typesetting gives a number (as the panels show one).
    text = str(text).replace("\u2212", "-").translate(_SPACES).strip()
    if not text:
        if default is not None:
            return default
        raise ValueError(f"{what} is required.")
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"{what} must be a number, not {text!r}.") from None
    if not math.isfinite(value):
        raise ValueError(f"{what} must be a finite number.")
    return value
