"""The design codes' checks of steel members, and what they go by beside the forces: the
strengths of the steel grades (grades), the buckling curves (curves) and how long each member is
when it buckles (lengths). runs gathers what acts along those lengths, checks says what a check
is, steel holds the sections that are checked, and en1993 and aisc360 have the checks of EN
1993-1-1 and of AISC 360-22.

What a person sets for them, the design code and what is typed of a member's lengths, is in
flexus.core.model.design. Pure: tables, arithmetic and geometry on numpy, no files.
docs/design-data.md, docs/design-checks.md and docs/design-checks-aisc.md describe it all, with the
sources.
"""
