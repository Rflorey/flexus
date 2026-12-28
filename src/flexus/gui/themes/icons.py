"""The desktop app's icons, as the mockups in docs/design draw them.

Written by docs/design/tools/design_tokens.py: don't edit it by hand. Change the design, run
the script, and commit both. tests/test_themes.py fails if the two disagree.

Each icon is SVG path data on a 20 by 20 grid, which the mockups stroke 1.5 px wide, whatever
size they draw it at, with round caps and joins, in the colour of what it stands beside.
"""


ICONS = {
    "chevR": "M8 5.5l4.5 4.5L8 14.5",
    "chevD": "M5.5 8l4.5 4.5L14.5 8",
    "chevU": "M5.5 12.5L10 8l4.5 4.5",
    "search": "M8.5 3.5a5 5 0 1 0 0 10a5 5 0 1 0 0-10zM12.2 12.2l4.3 4.3",
    "play": "M6.5 4.5v11l9-5.5z",
    "stop": "M5.5 5.5h9v9h-9z",
    "stepBack": "M5 4.5v11M15 5v10l-7.5-5z",
    "stepFwd": "M15 4.5v11M5 5v10l7.5-5z",
    "check": "M4.5 10.5l3.5 3.5 7.5-8",
    "plus": "M10 4.5v11M4.5 10h11",
    "winMin": "M5 10h10",
    "winMax": "M5.5 5.5h9v9h-9z",
    "winClose": "M5.5 5.5l9 9M14.5 5.5l-9 9",
    "warn": "M10 3.2l7.3 12.8H2.7zM10 8.2v3.8M10 14.1v.1",
    "collapse": "M6 4.5l4 3.5 4-3.5M6 15.5l4-3.5 4 3.5",
    "shareOut": "M10 12.5v-9M6.5 7L10 3.5 13.5 7M4.5 11.5v5h11v-5",
    "eye": "M1.8 10Q10 2 18.2 10Q10 18 1.8 10zM10 7.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5z",
    "camera": "M3 6.5h3l1.5-2h5l1.5 2h3v9H3zM10 8.25a2.75 2.75 0 1 0 0 5.5a2.75 2.75 0 1 0 0-5.5z",
    "fit": "M3.5 7.5v-4h4M12.5 3.5h4v4M16.5 12.5v4h-4M7.5 16.5h-4v-4",
    "cube": "M3.5 7.5h9v9h-9zM3.5 7.5L7 4h9l-3.5 3.5M12.5 16.5L16 13V4",
    "faceFront": "M3.5 7.5h9v9h-9z",
    "faceTop": "M3.5 7.5L7 4h9l-3.5 3.5z",
    "faceRight": "M12.5 7.5L16 4v9l-3.5 3.5z",
    "member": (
        "M6.2 13.8l7.6-7.6M5 12.4a1.6 1.6 0 1 0 0 3.2a1.6 1.6 0 1 0 0-3.2z"
        "M15 3.4a1.6 1.6 0 1 0 0 3.2a1.6 1.6 0 1 0 0-3.2z"
    ),
    "geometry": "M2.5 15h15M2.5 15l3.75-7.5h7.5L17.5 15M6.25 7.5L10 15l3.75-7.5",
    "material": "M10 3.5l7 3.5-7 3.5L3 7zM3 10.5l7 3.5 7-3.5M3 14l7 3.5 7-3.5",
    "section": "M4.5 4h11M4.5 16h11M10 4v12",
    "chs": (
        "M10 3.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13zM10 6.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7z"
    ),
    "support": "M10 4.5l4.5 8h-9zM3.5 12.5h13M6 12.5l-2 3M10 12.5l-2 3M14 12.5l-2 3",
    "connection": "M3 16.5l5.4-5M11.6 8.5L17 3.5M10 7.8a2.2 2.2 0 1 0 0 4.4a2.2 2.2 0 1 0 0-4.4z",
    "load": "M10 3v9M6.5 8.5L10 12l3.5-3.5M3.5 16h13",
    "weight": "M6 8h8l1.5 8.5h-11zM8 8a2 2 0 1 1 4 0",
    "crowd": (
        "M5 3.5v6M10 3.5v6M15 3.5v6M3.5 8l1.5 1.5L6.5 8M8.5 8l1.5 1.5L11.5 8M13.5 8l1.5 1.5L16.5 8"
        "M3 13.5h14"
    ),
    "wind": "M3 7.5h9.5a2.25 2.25 0 1 0-2.25-2.25M3 11h12.5a2.25 2.25 0 1 1-2.25 2.25M3 14.5h5",
    "combo": "M14.5 4.5h-9l5 5.5-5 5.5h9",
    "sStatic": "M2.5 12h15M4.5 12l-1.75 3h3.5zM15.5 12l-1.75 3h3.5zM10 3.5V9M7.5 6.5L10 9l2.5-2.5",
    "sModal": "M2.5 10c1.9-6 5.6-6 7.5 0s5.6 6 7.5 0",
    "sBuckling": "M7.5 3h5M7.5 17h5M10 3c4 3.5 4 10.5 0 14",
    "sNonlinear": (
        "M3 16.5c2.5-5.5 5.5-8.5 14-10M3 16.5l1.6-3.2M5.8 10.9l1.6-3.2M8.6 5.3l1.2-2.4"
        "M15.5 5.2a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3z"
    ),
    "sTransient": "M2.5 10H5l2-5 3 10 2.5-7 2 4h3",
    "increments": "M3 16.5h3.5V13H10V9.5h3.5V6H17",
    "curve": "M3.5 3.5v13h13M6 14c2.5-5 5.5-7.5 9.5-8.5",
    "forces": "M3 7h14M3 7c2.5 6.5 11.5 6.5 14 0M6.5 7v3.2M10 7v4.8M13.5 7v3.2",
    "reactions": "M5.5 17h9M10 17V5.5M6.5 9L10 5.5 13.5 9",
    "disp": "M6 12.5a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3zM7.2 12.8L15 5M10.5 5H15v4.5",
    "stress": "M7 7.5h6v5H7zM2.5 10H7M13 10h4.5M4 8.5L2.5 10 4 11.5M16 8.5l1.5 1.5-1.5 1.5",
    "util": (
        "M3.5 14.5a6.5 6.5 0 0 1 13 0M10 14.5l3.4-4.4"
        "M10 13.3a1.2 1.2 0 1 0 0 2.4a1.2 1.2 0 1 0 0-2.4z"
    ),
    "deformed": "M3 7c3.5 7 10.5 7 14 0M3 7l-1.5 2.6h3zM17 7l-1.5 2.6h3z",
    "ghost": "M2.5 8H5M7 8h2.5M11.5 8H14M16 8h1.5M2.5 12H5M7 12h2.5M11.5 12H14M16 12h1.5",
    "contours": (
        "M3 16.5c2.5-.8 4-3.5 7-3.5s4.5 2.7 7 3.5M3 12c2.5-.8 4-3.5 7-3.5s4.5 2.7 7 3.5"
        "M3 7.5c2.5-.8 4-3.5 7-3.5s4.5 2.7 7 3.5"
    ),
    "labels": "M3.5 3.5h6.2l6.8 6.8-6.2 6.2-6.8-6.8zM6.9 6.1a.8.8 0 1 0 0 1.6a.8.8 0 1 0 0-1.6z",
    "pickNode": (
        "M10 2.5V6M10 14v3.5M2.5 10H6M14 10h3.5M10 7.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5z"
    ),
    "pickMember": "M3 14.5l7.5-7.5M11.5 10.5l5.5 2-2.6 1.1-1.1 2.6z",
    "pathPlot": (
        "M3 14.5c3-7.5 7 2 14-6M3 13a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3z"
        "M17 7a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3z"
    ),
    "image": (
        "M3.5 4.5h13v11h-13zM3.5 13l4-4 3.5 3.5 2-2 3.5 3.5"
        "M12.75 7.25a.75.75 0 1 0 0 1.5a.75.75 0 1 0 0-1.5z"
    ),
    "csv": "M3.5 4.5h13v11h-13zM3.5 8.2h13M3.5 11.8h13M8 4.5v11",
    "report": "M5.5 2.5h6L15 6v11.5H5.5zM11.5 2.5V6H15M8 10h4.5M8 13h4.5",
    "ruler": "M2.8 13.2L13.2 2.8l4 4L6.8 17.2zM5.6 10.4l1.6 1.6M8.2 7.8l1.6 1.6M10.8 5.2l1.6 1.6",
    "cursor": "M5 3l10.5 6.2-4.6 1.2-2 4.4z",
    "solved": "M10 3a7 7 0 1 0 0 14a7 7 0 1 0 0-14zM6.8 10.2L9 12.4l4.2-4.6",
    "crosshair": "M10 2.5v15M2.5 10h15M10 6.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7z",
    "zoom": "M8.5 3.5a5 5 0 1 0 0 10a5 5 0 1 0 0-10zM12.2 12.2l4.3 4.3M8.5 6.5v4M6.5 8.5h4",
    "sliders": "M3.5 6h7M14 6h2.5M3.5 14h2.5M9.5 14h7M12.25 4v4M7.75 12v4",
    "pause": "M6 4.5h2.5v11H6zM11.5 4.5H14v11h-2.5z",
    "loop": (
        "M3.5 9.5V8.5a3.5 3.5 0 0 1 3.5-3.5h8.5M13 2.5L15.5 5 13 7.5"
        "M16.5 10.5v1a3.5 3.5 0 0 1-3.5 3.5H4.5M7 17.5L4.5 15 7 12.5"
    ),
    "clock": "M10 3a7 7 0 1 0 0 14a7 7 0 1 0 0-14zM10 6.2V10l2.6 1.6",
    "accel": "M10 2.75v14.5M7 5.75l3-3 3 3M7 14.25l3 3 3-3M3 10h2.5M14.5 10H17",
    "newStudy": "M11.5 3H5v14h10V6.5zM11.5 3v3.5H15M10 9v5.5M7.25 11.75h5.5",
    "duplicate": "M7 7h9.5v9.5H7zM13 7V3.5H3.5V13H7",
    "timeFn": "M2.5 10c1.25-4.5 2.5-4.5 3.75 0s2.5 4.5 3.75 0 2.5-4.5 3.75 0 2.5 4.5 3.75 0",
    "damping": "M10 2.5v6M7 8.5h6M5.5 6v7.5h9V6M10 13.5v4",
    "initCond": (
        "M3.5 3v14h14M5.5 8.5c2.75 0 3.5 6 6.25 6s3.5-3 5.75-3"
        "M5.2 8.5a1.7 1.7 0 1 1-3.4 0a1.7 1.7 0 1 1 3.4 0z"
    ),
    "runAll": "M3.5 5v10l6-5zM10.5 5v10l6-5z",
    "queue": (
        "M3.5 5.5h9M3.5 10h6M3.5 14.5h4.5M14 10.25a3.25 3.25 0 1 0 0 6.5a3.25 3.25 0 1 0 0-6.5z"
        "M14 12.2v1.5l1 .8"
    ),
    "probe": (
        "M10 17.25s-5-5.25-5-9.25a5 5 0 0 1 10 0c0 4-5 9.25-5 9.25z"
        "M10 6a2 2 0 1 0 0 4a2 2 0 1 0 0-4z"
    ),
    "animation": "M3.5 4.5h13v11h-13zM6.5 4.5v11M13.5 4.5v11M3.5 8h3M3.5 12h3M13.5 8h3M13.5 12h3",
    "walk": (
        "M11 2.6a1.4 1.4 0 1 0 0 2.8a1.4 1.4 0 1 0 0-2.8zM10.5 6.75l-1 4.5"
        "M9.5 11.25L7.5 14l-1.25 3.25M9.5 11.25l2.25 2.5 1.25 3.5M10.25 8l2.75 1.75"
        "M10.25 8L7.75 9.75"
    ),
    "ramp": "M2.5 15.5h4l7-11h4",
    "tHist": "M3 3.5v13h14M5 10q1.25-3.5 2.5 0t2.5 0 2.5 0 2.5 0",
    "envelope": "M2.5 10c3.75-6.5 11.25-6.5 15 0M2.5 10c3.75 6.5 11.25 6.5 15 0M2.5 10h15",
    "rigid": "M10 2.8l6.2 3.6v7.2L10 17.2l-6.2-3.6V6.4zM3.8 6.4L10 10l6.2-3.6M10 10v7.2",
    "flexBody": (
        "M2.5 8.5c2.5-2.5 5-2.5 7.5 0s5 2.5 7.5 0M2.5 12.5c2.5-2.5 5-2.5 7.5 0s5 2.5 7.5 0"
        "M2.5 8.5v4M17.5 8.5v4"
    ),
    "ground": "M3 5.5h14v3H3zM5.5 8.5L3 13M9.5 8.5L7 13M13.5 8.5L11 13M17 8.5l-2.5 4.5",
    "revolute": "M10 8a2 2 0 1 0 0 4a2 2 0 1 0 0-4zM16 10a6 6 0 1 1-1.76-4.24M14.24 3.26v2.5h-2.5",
    "prismatic": "M2.5 15h15M6.5 10h7v5h-7zM4 5.5h12M6 3.8L4 5.5l2 1.7M14 3.8l2 1.7-2 1.7",
    "spherical": (
        "M10 3.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7zM4.5 7a5.5 5.5 0 0 0 11 0M10 12.5v4M7 16.5h6"
    ),
    "fixed": "M6 9.5h8v7H6zM7.5 9.5V7a2.5 2.5 0 0 1 5 0v2.5",
    "motion": "M3 15.5c1.5-6 5.5-9.5 12-9.5M12.5 3.5L15 6l-2.5 2.5",
    "force": "M2.5 10h9M8.5 7l3 3-3 3M12.5 5.5h5v9h-5z",
    "actuator": (
        "M4.5 7.5H12v5H4.5zM12 10h3.5M17 8.5a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3z"
        "M3 8.5a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3z"
    ),
    "contact": (
        "M7 6.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7zM14 6.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7z"
        "M10.5 3.5v1.5M10.5 15v1.5"
    ),
    "hook": "M10.5 2.5h3M12 2.5V11a3.5 3.5 0 0 1-7 0V9",
    "sMultibody": (
        "M5.1 13.6L7.9 7.4M9.8 6.75l4.4 2.5M4.5 13.5a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3z"
        "M8.5 4.5a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3z"
        "M15.5 8.5a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3z"
    ),
    "link": "M3.5 10h13M6.5 7L3.5 10l3 3M13.5 7l3 3-3 3",
    "dims": "M4.5 4.5v11M15.5 4.5v11M4.5 10h11M7 7.75L4.5 10 7 12.25M13 7.75l2.5 2.25-2.5 2.25",
    "scaleBar": "M2.5 8h15v3.5h-15zM6.25 8v3.5M10 8v3.5M13.75 8v3.5M2.5 11.5v3M17.5 11.5v3",
    "scaleFill": "M2.5 8h3.75v3.5H2.5zM10 8h3.75v3.5H10z",
    "panelLeft": "M3.5 4.5h13v11h-13zM8 4.5v11",
    "panelRight": "M3.5 4.5h13v11h-13zM12 4.5v11",
    "panelBottom": "M3.5 4.5h13v11h-13zM3.5 11.5h13",
    "resetLayout": "M3.5 4.5h13v11h-13zM8 4.5v11M8 10.5h8.5",
    "appearance": "M10 3.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13zM10 3.5v13",
    "appearanceFill": "M10 3.5a6.5 6.5 0 0 0 0 13z",
    "table": "M3.5 4.5h13v11h-13zM3.5 8h13M3.5 11.75h13M7.75 8v7.5M12.25 8v7.5",
    "calc": "M10.6 4.6c-1.5-.5-2.7.1-3 1.8L6 15.4M4.6 9h4.8M11.6 9.4l4.4 6M16 9.4l-4.4 6",
    "close": "M5.5 5.5l9 9M14.5 5.5l-9 9",
    "about": "M10 3.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13zM10 9v4.5M10 6.6v.1",
    "trash": "M4.5 6h11M8 6V4h4v2M6 6l.7 10h6.6L14 6M8.5 9v4.5M11.5 9v4.5",
    "error": "M10 3.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13zM7.6 7.6l4.8 4.8M12.4 7.6l-4.8 4.8",
    "undo": "M7.5 4L4 7.5L7.5 11M4 7.5h8a4.5 4.5 0 0 1 0 9H9",
    "redo": "M12.5 4L16 7.5L12.5 11M16 7.5H8a4.5 4.5 0 0 0 0 9h3",
    "agent": (
        "M3.5 4h13v10H10l-3.5 3v-3h-3z"
        "M10 6c.3 1.9 1.1 2.7 3 3-1.9.3-2.7 1.1-3 3-.3-1.9-1.1-2.7-3-3 1.9-.3 2.7-1.1 3-3z"
    ),
    "folder": "M3 5.5h5l1.5 2H17v8H3z",
    "more": "M5 10h.01M10 10h.01M15 10h.01",
    "attach": (
        "M15 9.5l-5.6 5.6a3.4 3.4 0 0 1-4.8-4.8l6.3-6.3a2.2 2.2 0 0 1 3.1 3.1l-6.2 6.2"
        "a1 1 0 0 1-1.4-1.4l5.5-5.5"
    ),
    "spark": "M10 3.5l1.6 4.9 4.9 1.6-4.9 1.6-1.6 4.9-1.6-4.9-4.9-1.6 4.9-1.6z",
    "keyUp": "M10 16V4M5.5 8.5L10 4l4.5 4.5",
    "keyDown": "M10 4v12M5.5 11.5L10 16l4.5-4.5",
    "secCatalogue": "M4 3.5h12v13H4zM7 3.5v13M9.5 7h4M9.5 10h4",
    "secChannel": "M14.5 4h-9v12h9",
    "secTee": "M4.5 4h11M10 4v12",
    "secAngle": "M5.5 3.5v12.5h11",
    "secBox": "M4.5 3.5h11v13h-11zM7.5 6.5h5v7h-5z",
    "secRect": "M5.5 3.5h9v13h-9z",
    "secCircle": "M10 3.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13z",
    "secCustom": "M4 5l8-1.5 4.5 5-3 8H5.5L7.5 10z",
}

#: The 3D view's camera buttons, by the view each gives: an icon, stroked, with
#: one of its faces filled in, in the same colour, this opaque.
VIEWS = {
    "Front": ("cube", "faceFront", 0.35),
    "Top": ("cube", "faceTop", 0.35),
    "Right": ("cube", "faceRight", 0.35),
}

#: The icons also filled faintly, in the same colour, this opaque: the solid
#: shapes of the section calculator's list.
SHADES = {
    "secRect": 0.35,
    "secCircle": 0.35,
}

#: The Flexus mark, on a rounded square of the look's accent, its corners markR:
#: the path stroked in onAccent, this wide, and a dot of onAccent at (x, y),
#: this radius.
MARK = {
    "path": "M6.5 15.5V4.5h8M6.5 10h5.5M6.5 10l8-5.5",
    "stroke": 1.8,
    "dot": (6.5, 15.5, 1.6),
}

#: The Settings dialog's sections, in order: (name, icon, the part of the icon
#: filled in).
SETTINGS_SECTIONS = (
    ("General", "M3.5 6.5h13M3.5 13.5h13M7.5 4.5v4M12.5 11.5v4", ""),
    ("Appearance",
     "M10 3.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13zM10 3.5v13",
     "M10 3.5a6.5 6.5 0 0 0 0 13z"),
    ("Units", "M3 12.5l9.5-9.5 4.5 4.5-9.5 9.5zM6.5 9l1.5 1.5M9 6.5l1.5 1.5M11.5 4l1.5 1.5", ""),
    ("Solvers", "M3.5 14.5a6.5 6.5 0 1 1 13 0M10 14.5l3.5-4.5", ""),
    ("Files", "M3 5.5h5l1.5 2H17v8H3z", ""),
    ("Assistant", "M10 3.5l1.6 4.9 4.9 1.6-4.9 1.6-1.6 4.9-1.6-4.9-4.9-1.6 4.9-1.6z", ""),
    ("AI agents",
     (
         "M3.5 4h13v10H10l-3.5 3v-3h-3z"
         "M10 6c.3 1.9 1.1 2.7 3 3-1.9.3-2.7 1.1-3 3-.3-1.9-1.1-2.7-3-3 1.9-.3 2.7-1.1 3-3z"
     ),
     ""),
    ("Shortcuts", "M2.5 5.5h15v9h-15zM5.5 8.5h1M9.5 8.5h1M13.5 8.5h1M6 11.5h8", ""),
)
