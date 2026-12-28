"""Cross-sections: the shapes and their sizes, their outlines, the properties worked out from
them, and the catalogues of standard sizes (flexus.core.sections.catalogues).

Pure: geometry and arithmetic on numpy and scipy, no files. docs/sections.md describes the
shapes, their axes and how each property is worked out.
"""

from .compute import SectionProperties, outline, params_key, principal_angle, properties
from .shapes import (MOST_CORNERS, NEW_SHAPE_PARAMS, NEW_SHAPES, SHAPE_WORDS, ShapeError,
                     check_params, check_rings)

__all__ = ["MOST_CORNERS", "NEW_SHAPES", "NEW_SHAPE_PARAMS", "SHAPE_WORDS", "SectionProperties",
           "ShapeError", "check_params", "check_rings", "outline", "params_key",
           "principal_angle", "properties"]
