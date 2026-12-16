"""The desktop app's colours, and its window icon as coloured boxes.

Plain strings and numbers with no toolkit, so any window and its drawings can share them.
"""

SURFACE = "#ffffff"
INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
MEMBER = "#257de0"
LOAD = "#f47230"
SUPPORT = "#00b894"
# One hue, light to dark, for magnitudes. It starts at a mid-light step so that
# lines near zero stay visible on the white background.
RAMP = ("#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96", "#0e3d7e")
# Grey for hints, notes, units and the status bar; red for the message under a form that
# says why an input was refused.
HINT = "#5f5f5f"
ERROR = "#b3261e"
# The window icon, a portal frame, as (x1, y1, x2, y2, colour) on a 32-pixel grid. Each box
# covers x1 to x2 and y1 to y2 with the far edges left out, so it is x2 - x1 pixels wide,
# as Tk's PhotoImage.put(colour, to=box) fills it. At n pixels square, the Tk window puts
# each coordinate v at round(v * n / 32).
ICON = ((5, 6, 27, 10, MEMBER), (5, 6, 9, 25, MEMBER), (23, 6, 27, 25, MEMBER),
        (2, 25, 12, 29, SUPPORT), (20, 25, 30, 29, SUPPORT))
