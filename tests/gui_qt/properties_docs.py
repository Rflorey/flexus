"""What the three mockups' Properties panels say (docs/design/mockups/Main.dc.html,
Dynamics.dc.html and Multibody.dc.html), as flexus.app.inspector's Docs, so that the panel can
be given the mockups' own content and held to what they draw (test_properties_look.py).

The panel draws what a Doc says. The mockups also draw what no Doc here says, because the
app has no such data or control yet (a meter, a switch, a chip's button, inputs that edit):
those rows are left out, or stand as a plain row of the same height with no value, which
the tests mask. ``COMPARED`` says how many rows of each section of each screen are held to
the mockup, from the top: after them come the rows the Doc leaves out.
"""

from flexus.app.inspector import Doc, Line, Section

#: Each screen's sections (by name in the oracle), and how many rows of each are held to the
#: mockup, from the first: Main's Results has a meter and a chip after its third row; the
#: Dynamics Analysis, inputs after its second, and its Run info two rows of the study's own
#: (Status and a plain row: Steps stands for Ran), then rows the app has no data for;
#: Multibody's Definition holds Bodies' chips and Limits' inputs, which stand as plain rows of
#: their height, and Results a meter in Angle.
COMPARED = {
    "Main": {"Definition": 4, "Results at λ = 0.90": 3, "Study settings": 5},
    "Dynamics": {"Analysis": 2, "Run info": 2},
    "Multibody": {"Definition": 6, "Results at t = 3.20 s": 5, "Study settings": 0},
}
#: The section of the Doc that stands for each of the oracle's.
KEYS = {"Definition": "definition", "Analysis": "analysis", "Run info": "run",
        "Results at λ = 0.90": "results",
        "Results at t = 3.20 s": "results", "Study settings": "settings"}


def main():
    return Doc("member", "member", "Member B7", "Bottom chord", (
        Section("definition", "Definition", (
            Line("box", "Section", ("CHS 168.3×8",)),
            Line("box", "Material", ("S355",)),
            Line("plain", "Length", ("3.00 m",), mono=True),
            Line("box", "Releases", ("none",)))),
        Section("results", "Results at", (
            Line("result", "N", ("−412.6",), "kN"),
            Line("result", "My", ("18.4",), "kN·m"),
            Line("result", "Mz", ("3.1",), "kN·m")), "table", "λ = 0.90", True),
        Section("settings", "Study settings", (
            Line("setting", "Solver", ("Newton–Raphson (load control)",)),
            Line("setting", "Increments", ("20",)),
            Line("setting", "Tolerance", ("1e-6",)),
            Line("setting", "Geometric nonlinearity", ("Corotational",)),
            Line("setting", "Material", ("Fibre sections",))), "table", edit=True)))


def dynamics():
    return Doc("study", "sTransient", "Pedestrian walking", "Transient study", (
        Section("analysis", "Analysis", (
            Line("plain", "Type", ("Transient",), note="direct integration"),
            Line("box", "Integrator", ("HHT-α (α = −0.05)",)))),
        Section("run", "Run info", (
            Line("chip", "Status", ("Finished",), note="in 11.8 s"),
            Line("plain", "Steps", ("2001",), mono=True)), "table")))


def multibody():
    return Doc("node", "pickNode", "Boom pin R2", "Revolute joint", (
        Section("definition", "Definition", (
            Line("plain", "Bodies", ("",)),
            Line("box", "Axis", ("Global Y",)),
            Line("boxes", "Position", ("0.85", "0.00", "2.40"), "m"),
            Line("plain", "Limits", ("",)),
            Line("boxes", "Friction", ("0.02",), "Coulomb"),
            Line("boxes", "Pin Ø", ("90",), "mm"))),
        Section("results", "Results at", (
            Line("result", "Angle", ("38.6",), "°"),
            Line("result", "Rate", ("9.4",), "°/s"),
            Line("result", "Reaction", ("312.4",), "kN", strong=True),
            Line("result", "Fx", ("248.1",), "kN", indent=True),
            Line("result", "Fz", ("189.9",), "kN", indent=True)), "table", "t = 3.20 s", True),
        Section("settings", "Study settings", (), "table", edit=True,
                summary="Generalised-α integrator (ρ∞ = 0.8), index-3, step 0.005 s, duration 8 s")
        ))


DOCS = {"Main": main, "Dynamics": dynamics, "Multibody": multibody}
