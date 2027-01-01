"""What there is to say of the checks of each design code in that code's own words, for
flexus.app.checktext, which says the rest: a module for each code. CODES has them.

Each has SWAY, what the lines on how the frame sways go under, and sway(), which gives them;
floor(), what the checks suppose of level beams that nothing in the model holds sideways;
on_axes() and on_forces(), what the letters in the numbers of a check mean and which forces it went
by; on_sections() and on_steel(), what a person has to know of the sections and the materials;
torsion_over(), which members have more torsion than may be left out, with OVER, how much that is;
class_cell(), what a table says of the class of a section; and LEAVES_OUT, what the checks don't
look at.
"""

from . import aisc360, en1993

__all__ = ["CODES"]

CODES = {"en-1993": en1993, "aisc-lrfd": aisc360, "aisc-asd": aisc360}
