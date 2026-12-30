"""The design codes' checks of steel members, and what they go by beside the forces: the
strengths of the steel grades (grades), the buckling curves (curves) and how long each member is
when it buckles (lengths). runs gathers what acts along those lengths, checks says what a check
is, and en1993 has those of EN 1993-1-1; the ones of AISC 360 are still to come.

What a person sets for them, the design code and what is typed of a member's lengths, is in
flexus.core.model.design. Pure: tables, arithmetic and geometry on numpy, no files.
docs/design-data.md and docs/design-checks.md describe it all, with the sources.
"""
