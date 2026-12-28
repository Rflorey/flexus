"""The straight lines of a DXF drawing, by layer, in the drawing's own coordinates.

LINE, LWPOLYLINE and POLYLINE (2D and 3D) give segments, those inside block references too.
Everything else is counted as skipped, by type and layer, and so is each arc in a polyline.
ezdxf reads the file, and is imported when one is read.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .files import ReadError, check_size, missing_library

__all__ = ["ARC", "Drawing", "Segment", "library_refusal", "read_dxf",
           "read_outlines"]

#: What the skipped count calls a polyline's curved segment.
ARC = "arc in a polyline"
#: The length units ($INSUNITS) that Flexus has, and the names of others a drawing may say.
_UNITS = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
_OTHER_UNITS = {3: "miles", 7: "km", 8: "microinches", 9: "mils", 10: "yards", 11: "angstroms",
                12: "nanometres", 13: "microns", 14: "decimetres", 15: "decametres",
                16: "hectometres", 17: "gigametres", 18: "astronomical units",
                19: "light years", 20: "parsecs", 21: "US survey feet"}
#: The most entities and segments, blocks exploded, that are read from one drawing.
_MOST = 500_000
_DEEPEST = 16  # blocks within blocks


@dataclass(frozen=True)
class Segment:
    layer: str
    start: tuple  # (x, y, z) in the drawing's coordinates and unit
    end: tuple


@dataclass
class Drawing:
    unit: str | None  # "m", "mm", "cm", "ft" or "in"; None if it says none that Flexus has
    unit_name: str | None  # what it says, if that is a unit Flexus doesn't have
    layers: list = field(default_factory=list)
    segments: list = field(default_factory=list)
    entities: Counter = field(default_factory=Counter)  # (type, layer) -> count
    skipped: Counter = field(default_factory=Counter)  # (type, layer) -> count


def library_refusal():
    """Why no DXF can be read here, in a sentence, or None: ezdxf comes with the files
    extra."""
    try:
        import ezdxf  # noqa: F401
    except ImportError:
        return str(missing_library("DXF drawings", "ezdxf"))
    return None


def read_dxf(path):
    """The Drawing in the DXF file at ``path``."""
    path, document = _open(path)
    try:
        code = document.header.get("$INSUNITS", 0)
        drawing = Drawing(_UNITS.get(code), _OTHER_UNITS.get(code))
        _walk(document.modelspace(), None, drawing, 0)
        names = [layer.dxf.name for layer in document.layers]
        names += [layer for _, layer in drawing.entities]
        drawing.layers = list(dict.fromkeys(names))
    except ReadError:
        raise
    except Exception:  # a damaged file raises whatever its damage leads to
        raise ReadError(f"{path.name} couldn't be read as a DXF drawing.") from None
    return drawing


def read_outlines(path, chord=1e-4):
    """(unit, outlines) of the closed polylines in the DXF file at ``path``: ``unit`` as
    Drawing.unit, and each outline a list of (x, y) corners in the drawing's unit, its curved
    segments as chords within ``chord`` of the polyline's size. Block references and open
    polylines are left out."""
    path, document = _open(path)
    from ezdxf.path import make_path

    outlines, total = [], 0
    try:
        unit = _UNITS.get(document.header.get("$INSUNITS", 0))
        for entity in document.modelspace().query("LWPOLYLINE POLYLINE"):
            if entity.dxftype() == "POLYLINE" and not (entity.is_2d_polyline
                                                       or entity.is_3d_polyline):
                continue
            path_ = make_path(entity)
            if len(path_) == 0:
                continue
            box = path_.control_vertices()
            size = max(max(v.x for v in box) - min(v.x for v in box),
                       max(v.y for v in box) - min(v.y for v in box))
            closed = (entity.closed if entity.dxftype() == "LWPOLYLINE"
                      else entity.is_closed)
            if size <= 0 or not (closed or path_.start.isclose(path_.end, abs_tol=size * 1e-6)):
                continue
            points = [(float(v.x), float(v.y)) for v in path_.flattening(size * chord)]
            if len(points) > 1 and abs(points[0][0] - points[-1][0]) <= size * 1e-6 \
                    and abs(points[0][1] - points[-1][1]) <= size * 1e-6:
                points.pop()
            total += len(points)
            if total > _MOST:
                raise ReadError("The drawing has too many corners to read.")
            outlines.append(points)
    except ReadError:
        raise
    except Exception:
        raise ReadError(f"{path.name} couldn't be read as a DXF drawing.") from None
    return unit, outlines


def _open(path):
    """(path, ezdxf's document) of the DXF file at ``path``."""
    path = Path(path)
    if path.suffix.lower() == ".dwg":
        raise ReadError("Flexus doesn't read DWG drawings: save it as DXF.")
    check_size(path)
    with open(path, "rb") as fh:
        if fh.read(4) == b"AC10":
            raise ReadError(f"{path.name} is a DWG drawing: save it as DXF.")
    try:
        import ezdxf
    except ImportError:
        raise missing_library("DXF drawings", "ezdxf") from None
    log = logging.getLogger("ezdxf")
    if not log.handlers:  # its warnings quote the drawing, and nothing from a file is logged
        log.addHandler(logging.NullHandler())
        log.propagate = False
    try:
        return path, ezdxf.readfile(path)
    except Exception:  # a damaged file raises whatever its damage leads to
        raise ReadError(f"{path.name} couldn't be read as a DXF drawing.") from None


def _walk(entities, block_layer, drawing, depth):
    for entity in entities:
        kind = entity.dxftype()
        layer = entity.dxf.get("layer", "0")
        if layer == "0" and block_layer is not None:
            layer = block_layer  # as CAD programs draw layer 0 inside a block
        if sum(drawing.entities.values()) >= _MOST or len(drawing.segments) >= _MOST:
            raise ReadError("The drawing has too many entities to read.")
        drawing.entities[kind, layer] += 1
        if kind == "INSERT":
            if depth >= _DEEPEST:
                drawing.skipped["block nested too deep", layer] += 1
                continue
            inserts = entity.multi_insert() if entity.mcount > 1 else (entity,)
            for insert in inserts:
                def lost(skipped, reason, layer=layer):
                    drawing.skipped[skipped.dxftype(), layer] += 1

                _walk(insert.virtual_entities(skipped_entity_callback=lost), layer, drawing,
                      depth + 1)
        elif kind == "LINE":
            _add(drawing, layer, entity.dxf.start, entity.dxf.end)
        elif kind == "LWPOLYLINE":
            ocs, elevation = entity.ocs(), entity.dxf.elevation
            points = [(ocs.to_wcs((x, y, elevation)), bulge)
                      for x, y, bulge in entity.get_points("xyb")]
            _chain(drawing, layer, points, entity.closed)
        elif kind == "POLYLINE" and (entity.is_2d_polyline or entity.is_3d_polyline):
            vertices = [v for v in entity.vertices if not v.dxf.flags & 16]  # spline frame
            if entity.is_2d_polyline:
                ocs, elevation = entity.ocs(), entity.dxf.elevation.z
                points = [(ocs.to_wcs((v.dxf.location.x, v.dxf.location.y, elevation)),
                           v.dxf.bulge) for v in vertices]
            else:
                points = [(v.dxf.location, 0.0) for v in vertices]
            _chain(drawing, layer, points, entity.is_closed)
        else:
            drawing.skipped[kind, layer] += 1


def _chain(drawing, layer, points, closed):
    """The segments of a polyline through ``points``, (point, bulge of the segment from it)."""
    ends = points[1:] + points[:1] if closed and len(points) > 2 else points[1:]
    for (start, bulge), (end, _) in zip(points, ends, strict=False):
        if bulge:
            drawing.skipped[ARC, layer] += 1
        else:
            _add(drawing, layer, start, end)


def _add(drawing, layer, start, end):
    drawing.segments.append(Segment(layer, tuple(map(float, start)), tuple(map(float, end))))
