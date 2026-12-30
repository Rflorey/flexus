"""Display units for the desktop app, and standard gravity.

A project stores every value in SI base units (m, N, Pa, kg, rad), except member roll
angles, which are in degrees. The app shows and accepts the units the person chooses,
converting at the edges of the UI: a ``Units`` says which, per quantity, and ``use`` makes
one the units everything below shows and reads. Until something calls ``use``, which the
classic Tk app and the command line never do, they are metric: m, mm, kN, kN·m, kN/m, MPa,
GPa, kg/m³ and rad, and for sections' properties cm³, ×10³ cm⁶ and kg/m.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

#: Standard gravity (m/s²), which turns a mass into its weight.
GRAVITY = 9.80665

#: The exact sizes of the imperial units, in SI.
FOOT, INCH = 0.3048, 0.0254
POUND = 0.45359237  # kg
LBF = POUND * GRAVITY  # N: 4.4482216152605 N, exactly, by the definition of the pound-force
KIP = 1000 * LBF

#: The quantities, in the order the Units page lists them (column by column) with the words
#: it names them in.
QUANTITIES = {
    "length": "Lengths", "dim": "Section dimensions", "area": "Areas",
    "inertia": "Second moments", "disp": "Displacements", "rotation": "Rotations",
    "force": "Forces", "moment": "Moments", "line_load": "Line loads", "stress": "Stresses",
    "modulus": "Elastic modulus", "density": "Density",
    "section_modulus": "Section moduli", "warping": "Warping constants",
    "mass_length": "Mass per length",
}

#: Quantity -> each unit it can be shown in, with the size of one in SI base units, as
#: (label, factor): the first is the metric default.
UNIT_TABLE = {
    "length": {"m": 1.0, "mm": 1e-3, "cm": 1e-2, "ft": FOOT, "in": INCH},
    "dim": {"mm": 1e-3, "cm": 1e-2, "m": 1.0, "in": INCH},
    "area": {"mm²": 1e-6, "cm²": 1e-4, "m²": 1.0, "in²": INCH ** 2},
    # as in metric section tables: 8356 cm⁴ is 83.56 of the ×10⁶ mm⁴
    "inertia": {"×10⁶ mm⁴": 1e-6, "mm⁴": 1e-12, "cm⁴": 1e-8, "m⁴": 1.0, "in⁴": INCH ** 4},
    "disp": {"mm": 1e-3, "m": 1.0, "in": INCH, "ft": FOOT},
    "rotation": {"rad": 1.0, "mrad": 1e-3, "°": math.pi / 180},
    "force": {"kN": 1e3, "N": 1.0, "MN": 1e6, "kip": KIP, "lbf": LBF},
    "moment": {"kN·m": 1e3, "N·m": 1.0, "N·mm": 1e-3, "kip·ft": KIP * FOOT,
               "kip·in": KIP * INCH},
    "line_load": {"kN/m": 1e3, "N/mm": 1e3, "kip/ft": KIP / FOOT, "kip/in": KIP / INCH},
    "stress": {"MPa": 1e6, "N/mm²": 1e6, "kPa": 1e3, "ksi": KIP / INCH ** 2,
               "psi": LBF / INCH ** 2},
    "modulus": {"GPa": 1e9, "MPa": 1e6, "N/mm²": 1e6, "ksi": KIP / INCH ** 2},
    "density": {"kg/m³": 1.0, "t/m³": 1e3, "lb/ft³": POUND / FOOT ** 3},
    # a section's elastic and plastic moduli (W), not E, which is "modulus"
    "section_modulus": {"cm³": 1e-6, "mm³": 1e-9, "m³": 1.0, "in³": INCH ** 3},
    # as in metric section tables: IPE 300's 125.9 × 10³ cm⁶
    "warping": {"×10³ cm⁶": 1e-9, "cm⁶": 1e-12, "mm⁶": 1e-18, "m⁶": 1.0, "in⁶": INCH ** 6},
    "mass_length": {"kg/m": 1.0, "lb/ft": POUND / FOOT},
}
#: The units the Units page offers for each quantity, in the order it lists them (a unit
#: only the table above has, lbf, still reads from a file).
OPTIONS = {
    "length": ("m", "mm", "cm", "ft", "in"), "dim": ("mm", "cm", "m", "in"),
    "area": ("mm²", "cm²", "m²", "in²"),
    "inertia": ("×10⁶ mm⁴", "mm⁴", "cm⁴", "m⁴", "in⁴"), "disp": ("mm", "m", "in", "ft"),
    "rotation": ("rad", "mrad", "°"), "force": ("kN", "N", "MN", "kip"),
    "moment": ("kN·m", "N·m", "N·mm", "kip·ft", "kip·in"),
    "line_load": ("kN/m", "N/mm", "kip/ft", "kip/in"),
    "stress": ("MPa", "N/mm²", "kPa", "ksi", "psi"),
    "modulus": ("GPa", "MPa", "N/mm²", "ksi"), "density": ("kg/m³", "t/m³", "lb/ft³"),
    "section_modulus": ("cm³", "mm³", "m³", "in³"),
    "warping": ("×10³ cm⁶", "cm⁶", "mm⁶", "m⁶", "in⁶"), "mass_length": ("kg/m", "lb/ft"),
}
CUSTOM = "Custom units"


@dataclass(frozen=True)
class Units:
    """The unit each quantity is shown and typed in: ``labels``, one for each of QUANTITIES
    in its order, each one of UNIT_TABLE's for it. A project holds one."""

    labels: tuple

    def __post_init__(self):
        labels = tuple(self.labels)
        if len(labels) != len(QUANTITIES):
            raise ValueError("Units needs a unit for each of the quantities.")
        for quantity, label in zip(QUANTITIES, labels, strict=True):
            if label not in UNIT_TABLE[quantity]:
                raise ValueError(f"{label!r} isn't a unit of {QUANTITIES[quantity].lower()}.")
        object.__setattr__(self, "labels", labels)

    @classmethod
    def of(cls, mapping):
        """The Units that shows each quantity in the unit ``mapping`` (quantity -> label)
        gives, and any it leaves out in the metric default (the first of its list)."""
        unknown = [key for key in mapping if key not in QUANTITIES]
        if unknown:
            raise ValueError(f"{unknown[0]!r} isn't a quantity.")
        return cls(tuple(mapping.get(q, next(iter(UNIT_TABLE[q]))) for q in QUANTITIES))

    def label(self, quantity):
        return self.labels[_INDEX[quantity]]

    def as_dict(self):
        return dict(zip(QUANTITIES, self.labels, strict=True))

    def with_unit(self, quantity, label):
        """These units but for ``quantity``, shown in ``label``."""
        return Units.of({**self.as_dict(), quantity: label})

    @property
    def system(self):
        """The name of the unit system these are, or None: they are Custom."""
        for name, system in SYSTEMS.items():
            if system.labels == self.labels:
                return name
        return None

    @property
    def closest_system(self):
        """The name of the unit system these differ from in the fewest quantities (these
        themselves, if they are one; the first of the systems on a tie): what a Custom set is
        taken as based on."""
        def apart(name):
            return sum(a != b for a, b in zip(SYSTEMS[name].labels, self.labels, strict=True))

        return min(SYSTEMS, key=apart)

    @property
    def name(self):
        """The system's name, such as "SI · kN, m", or "Custom units"."""
        return self.system or CUSTOM

    @property
    def shorthand(self):
        """Length, force and time: "m · kN · s", as the status bar says it."""
        return f"{self.label('length')} · {self.label('force')} · s"

    def to_json(self):
        """What a project file keeps: the system's name, or each quantity's unit."""
        return self.system or self.as_dict()

    @classmethod
    def from_json(cls, value):
        """The Units a project file's ``value`` stands for (to_json's). Raises ValueError,
        saying why, for one that names no system or has a unit that isn't one. A quantity a
        file leaves out, as one saved before it was added does, takes the unit of the system
        that the file's other units are closest to."""
        if isinstance(value, str):
            if value in SYSTEMS:
                return SYSTEMS[value]
            raise ValueError(f"{value!r} isn't a unit system.")
        if isinstance(value, dict):
            given = cls.of(value)
            missing = [q for q in QUANTITIES if q not in value]
            if not missing:
                return given

            def apart(name):
                system = SYSTEMS[name]
                return sum(system.label(q) != given.label(q) for q in value if q in QUANTITIES)

            base = SYSTEMS[min(SYSTEMS, key=apart)]
            return cls.of({**{q: base.label(q) for q in missing}, **value})
        raise ValueError("The units must be a system's name or a unit for each quantity.")


_INDEX = {quantity: index for index, quantity in enumerate(QUANTITIES)}


def _system(**labels):
    return Units.of(labels)


#: The four unit systems, by name, in the order the Units page lists them.
SYSTEMS = {
    "SI · kN, m": _system(),
    "SI · N, mm": _system(length="mm", inertia="mm⁴", force="N", moment="N·mm",
                          line_load="N/mm", stress="N/mm²", modulus="N/mm²",
                          section_modulus="mm³", warping="mm⁶"),
    "US · kip, ft": _system(length="ft", dim="in", area="in²", inertia="in⁴", disp="in",
                            force="kip", moment="kip·ft", line_load="kip/ft", stress="ksi",
                            modulus="ksi", density="lb/ft³", section_modulus="in³",
                            warping="in⁶", mass_length="lb/ft"),
    "US · kip, in": _system(length="in", dim="in", area="in²", inertia="in⁴", disp="in",
                            force="kip", moment="kip·in", line_load="kip/in", stress="ksi",
                            modulus="ksi", density="lb/ft³", section_modulus="in³",
                            warping="in⁶", mass_length="lb/ft"),
}
DEFAULT = SYSTEMS["SI · kN, m"]

#: Quantity -> (unit label, size of one display unit in SI base units): what is shown now.
#: ``use`` changes it in place, so what holds a reference sees the change.
UNITS = {q: (label, UNIT_TABLE[q][label]) for q, label in DEFAULT.as_dict().items()}
_current = DEFAULT


def use(choice=None):
    """Show and read values in ``choice``: a Units, or the name of a system, or None for the
    metric default. Returns the Units now in use."""
    global _current
    if choice is None:
        choice = DEFAULT
    elif isinstance(choice, (str, dict)):
        choice = Units.from_json(choice)
    _current = choice
    for quantity, label in choice.as_dict().items():
        UNITS[quantity] = (label, UNIT_TABLE[quantity][label])
    return choice


def current():
    """The Units in use."""
    return _current


def default_unit(quantity):
    """The metric default unit of ``quantity``, whatever is in use."""
    return DEFAULT.label(quantity)


def unit(quantity):
    return UNITS[quantity][0]


def factor(quantity, label):
    """The size of one ``label`` of ``quantity`` in SI base units."""
    return UNIT_TABLE[quantity][label]


def convert(quantity, value, source, target):
    """``value`` in the unit ``source`` of ``quantity``, in ``target``."""
    return value * UNIT_TABLE[quantity][source] / UNIT_TABLE[quantity][target]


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


#: How many decimals a length has in each unit where a column of them is to line up.
_LENGTH_PLACES = {"m": 2, "mm": 0, "cm": 0, "ft": 2, "in": 1}


def fmt_length(value):
    """A length (m) in the unit shown, with as many decimals as any other in that unit: "3.00"
    m, "3000" mm. One of 0, which says that there is none, is "0"."""
    places = _LENGTH_PLACES[unit("length")]
    return f"{to_display('length', value):.{places}f}" if value else "0"


def round_length(value):
    """A length (m) as fmt_length shows it, to be kept as what it says."""
    return to_si("length", float(fmt_length(value)))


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
