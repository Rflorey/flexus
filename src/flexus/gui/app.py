"""The desktop app's main window."""

from __future__ import annotations

import re
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
import traceback
from dataclasses import dataclass
from tkinter import filedialog, messagebox, ttk

import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

from .. import __version__
from ..app import reports, templates
from ..app.jobs import ThreadJobRunner
from ..app.session import ProjectSession
from ..core import units
from ..core.model.project import MAX_ELEMENTS, MAX_MODES, ProjectError
from . import editors, plots

REPO_URL = "https://github.com/Rflorey/flexus"
FILE_TYPES = [("Flexus project", "*.json"), ("All files", "*.*")]
MODEL, DEFLECTED, STRESS, MODES, BUCKLING = (
    "Model", "Deflected shape", "Stress", "Mode shapes", "Buckling shapes")
# The window icon, a portal frame, as (x1, y1, x2, y2, colour) on a 32-pixel grid.
ICON = ((5, 6, 27, 10, plots.MEMBER), (5, 6, 9, 25, plots.MEMBER), (23, 6, 27, 25, plots.MEMBER),
        (2, 25, 12, 29, plots.SUPPORT), (20, 25, 30, 29, plots.SUPPORT))

QUICK_START = "\n".join((
    "1.  Nodes: add the joints of your frame. Coordinates are in metres, and Z points up.",
    "2.  Members: join pairs of nodes, and pick a section and a material for each.",
    "3.  Supports: choose the nodes that are held and what they hold. Fixed and Pinned are the "
    "usual choices.",
    "4.  Point loads and Member loads: add forces at nodes (kN) or loads spread along members "
    "(kN/m). Gravity loads are negative Z.",
    "5.  Press Run analysis (F5).",
    "",
    "Then look at:",
    "•  3D view: the deflected shape, stresses and mode shapes. Drag to rotate; the View "
    "buttons give straight-on views.",
    "•  Results: tables of movements, reactions, member forces and frequencies. Export them to "
    "CSV for Excel.",
    "•  Member diagrams: axial force, shear, torsion and bending along any member. Point at a "
    "chart to read values.",
    "",
    "Tips",
    "•  For a flat frame drawn in the X–Z plane, tick Planar frame. It holds the out-of-plane "
    "movement for you.",
    "•  Selecting a row in any table highlights that part of the model in the 3D view.",
    "•  File ▸ New from example has ready-made models to explore.",
))

CONVENTIONS = """\
Units
Lengths in m, section sizes in mm, areas in mm², second moments of area in 10⁶ mm⁴ (so 8356 \
cm⁴ is 83.56), forces in kN, moments in kN·m, distributed loads in kN/m, Young's modulus in GPa, \
stresses in MPa. Project files store SI base units.

Global axes
X and Y are horizontal and Z points up. Gravity, including self-weight, acts in −Z.

Member axes
Local x runs from a member's start node to its end node. Local z is the depth direction of the \
section: it points up on horizontal and sloping members, and along −X on vertical members. Local y \
completes a right-handed set. The roll angle turns the section about local x.

Sections
b (width) is measured along local y and h (depth) along local z. Iy, the second moment of area \
about local y, resists bending in the local x–z plane, so it is the strong axis when h is larger \
than b. For a general section, \
cy and cz are the distances from the centroid to the outer fibres; they are needed for stresses.

Member results
N is the axial force, positive in tension. Vy and Vz are shear forces, T is torsion, and My and Mz \
are bending moments about local y and z. Stresses are normal stresses at the outer fibres; shear \
and torsional stresses are not included.

End releases
A pin frees both bending rotations at that end of a member. Torsion stays connected.

Analysis
Each member is split into the number of elements set in the toolbar. Static results are exact for \
these loads; natural frequencies and buckling loads get more accurate with more elements."""


# An analysis that takes longer than this gets a progress window; shorter ones don't flash one.
PROGRESS_DELAY = 0.4  # seconds
POLL_MS = 50


@dataclass
class _Job:
    """The analysis running now: its handle, the project's revision it solves, when it
    started, and whether the person asked it to stop."""

    handle: object
    revision: object
    started: float
    stopping: bool = False


class App:
    """The main window: input tables on the left, the 3D view and results on the right.

    Analyses run as jobs on ``runner``, a worker thread each by default, so the window stays
    responsive. Tests pass runners of their own.
    """

    def __init__(self, root, path=None, runner=None):
        self.root = root
        self.session = ProjectSession(templates.blank())
        self.runner = runner or ThreadJobRunner()
        self.job = None  # the analysis running now, if any
        self.progress_window = None
        self._poll_after = None
        self.highlight = None
        self.readouts = {}
        self.pending_view = None
        self.result_frames = []
        self.ui_scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        root.report_callback_exception = self._report_error
        plots.apply_style()
        self._setup_style()
        self._set_icon()
        root.minsize(min(self.px(980), int(0.9 * root.winfo_screenwidth())),
                     min(self.px(620), int(0.85 * root.winfo_screenheight())))
        self._build_menu()
        self._build_toolbar()
        self._build_statusbar()
        self._build_body()
        self._bind_keys()
        self._guard_wheels(root)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.bind("<Destroy>", self._destroyed, add="+")
        self._place_window()
        self.load_project(self.project, None)
        self.status("Start on the Nodes tab, or open a ready-made model from File ▸ New from "
                    "example.")
        if path:
            self.open(path)

    def px(self, n):
        """Scale a size in pixels for the screen's DPI."""
        return int(round(n * self.ui_scale))

    # ---- window -------------------------------------------------------------------------
    def _setup_style(self):
        style = ttk.Style(self.root)
        if sys.platform == "win32" and "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names() and sys.platform.startswith("linux"):
            style.theme_use("clam")
        base = tkfont.nametofont("TkDefaultFont")
        self.bold = base.copy()
        self.bold.configure(weight="bold")
        style.configure("Treeview", rowheight=int(base.metrics("linespace") * 1.4))
        style.configure("TNotebook.Tab", padding=(self.px(7), self.px(3)))
        style.configure("Accent.TButton", font=self.bold, padding=(self.px(10), self.px(4)))
        style.configure("Hint.TLabel", foreground="#5f5f5f")
        style.configure("Error.TLabel", foreground="#b3261e")

    def _set_icon(self):
        self.icons = []
        for n in (64, 32, 16):
            image = tk.PhotoImage(master=self.root, width=n, height=n)
            for *box, colour in ICON:
                image.put(colour, to=tuple(round(v * n / 32) for v in box))
            self.icons.append(image)
        self.root.iconphoto(True, *self.icons)

    def _report_error(self, kind, error, tb):
        """Show unexpected errors in a dialog: the app may be running without a console."""
        traceback.print_exception(kind, error, tb)
        messagebox.showerror("Unexpected error", f"Something went wrong:\n\n{kind.__name__}: "
                             f"{error}", parent=self.root)

    def _place_window(self):
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w, h = min(int(sw * 0.92), self.px(1560)), min(int(sh * 0.88), self.px(980))
        self.root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")

    def _build_menu(self):
        bar = tk.Menu(self.root)
        file = tk.Menu(bar, tearoff=False)
        file.add_command(label="New", accelerator="Ctrl+N", command=self.new)
        examples = tk.Menu(file, tearoff=False)
        for name in templates.EXAMPLES:
            examples.add_command(label=name, command=lambda n=name: self.new_example(n))
        file.add_cascade(label="New from example", menu=examples)
        file.add_command(label="Open…", accelerator="Ctrl+O", command=self.open)
        file.add_separator()
        file.add_command(label="Save", accelerator="Ctrl+S", command=self.save)
        file.add_command(label="Save as…", accelerator="Ctrl+Shift+S", command=self.save_as)
        file.add_separator()
        file.add_command(label="Export results to CSV…", command=self.export_results)
        file.add_separator()
        file.add_command(label="Exit", command=self.quit)
        bar.add_cascade(label="File", menu=file)

        run = tk.Menu(bar, tearoff=False)
        run.add_command(label="Run analysis", accelerator="F5", command=self.run_analysis)
        bar.add_cascade(label="Analysis", menu=run)

        info = tk.Menu(bar, tearoff=False)
        info.add_command(label="Quick start", accelerator="F1",
                         command=lambda: self._show_text("Quick start", QUICK_START))
        info.add_command(label="Units and axes",
                         command=lambda: self._show_text("Units and axes", CONVENTIONS))
        info.add_separator()
        info.add_command(label="About Flexus", command=self.show_about)
        bar.add_cascade(label="Help", menu=info)
        self.root.configure(menu=bar)

    def _build_toolbar(self):
        px = self.px
        bar = ttk.Frame(self.root, padding=(px(8), px(6)))
        bar.pack(side="top", fill="x")
        ttk.Button(bar, text="▶  Run analysis", style="Accent.TButton",
                   command=self.run_analysis).pack(side="left")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=px(12))
        self.var_planar = tk.BooleanVar()
        ttk.Checkbutton(bar, text="Planar frame (X–Z)", variable=self.var_planar,
                        command=self._settings_changed).pack(side="left")
        self.var_self_weight = tk.BooleanVar()
        ttk.Checkbutton(bar, text="Include self-weight", variable=self.var_self_weight,
                        command=self._settings_changed).pack(side="left", padx=(px(14), 0))
        self.var_elements = tk.StringVar()
        self.var_modes = tk.StringVar()
        for label, var, high in (("Elements per member", self.var_elements, MAX_ELEMENTS),
                                 ("Modes", self.var_modes, MAX_MODES)):
            ttk.Label(bar, text=label).pack(side="left", padx=(px(18), px(4)))
            box = ttk.Spinbox(bar, from_=1, to=high, width=4, textvariable=var,
                              command=self._settings_changed)
            box.pack(side="left")
            box.bind("<Return>", self._settings_changed)
            box.bind("<FocusOut>", self._settings_changed)

    def _build_statusbar(self):
        bar = ttk.Frame(self.root, padding=(self.px(8), self.px(3)))
        bar.pack(side="bottom", fill="x")
        self.status_var = tk.StringVar()
        ttk.Label(bar, textvariable=self.status_var, style="Hint.TLabel").pack(side="left")
        ttk.Label(bar, text="m · kN · kN·m · MPa   |   Z is up", style="Hint.TLabel").pack(
            side="right")

    def _build_body(self):
        self.panes = panes = ttk.PanedWindow(self.root, orient="horizontal")
        panes.pack(side="top", fill="both", expand=True, padx=self.px(8), pady=(0, self.px(4)))
        self.inputs = ttk.Notebook(panes)
        self.editors = [tab(self.inputs, self) for tab in editors.TABS]
        for tab in self.editors:
            self.inputs.add(tab, text=tab.title)
        self.inputs.bind("<<NotebookTabChanged>>", self._input_tab_changed)
        # When the window is resized, the drawings take two thirds of the change.
        panes.add(self.inputs, weight=1)
        self.outputs = ttk.Notebook(panes)
        panes.add(self.outputs, weight=2)
        self._build_view_tab()
        self._build_results_tab()
        self._build_diagram_tab()
        self.split_done = False
        panes.bind("<Configure>", self._first_split)

    def _first_split(self, event):
        """Once the window has its real size, give the tables what they need, up to 48%."""
        if self.split_done or event.width < self.px(700):
            return
        self.split_done = True
        width = min(self.inputs.winfo_reqwidth(), int(0.48 * event.width))
        width = max(width, int(0.34 * event.width))
        self.root.after_idle(lambda: self.panes.sashpos(0, width))

    def _build_view_tab(self):
        px = self.px
        frame = ttk.Frame(self.outputs, padding=px(4))
        self.outputs.add(frame, text="3D view")
        bar = ttk.Frame(frame)
        bar.pack(side="top", fill="x", pady=(0, px(4)))
        ttk.Label(bar, text="Show").pack(side="left")
        self.var_show = tk.StringVar(value=MODEL)
        self.show_box = ttk.Combobox(bar, textvariable=self.var_show, values=[MODEL],
                                     state="readonly", width=16)
        self.show_box.pack(side="left", padx=(px(4), px(12)))
        self.show_box.bind("<<ComboboxSelected>>", lambda _e: self._show_changed())
        ttk.Label(bar, text="Mode").pack(side="left")
        self.var_mode = tk.StringVar()
        self.mode_box = ttk.Combobox(bar, textvariable=self.var_mode, state="disabled", width=18)
        self.mode_box.pack(side="left", padx=(px(4), px(12)))
        self.mode_box.bind("<<ComboboxSelected>>", lambda _e: self.redraw_view())
        ttk.Label(bar, text="Exaggeration").pack(side="left")
        self.var_scale = tk.StringVar(value="Auto")
        scale = ttk.Combobox(bar, textvariable=self.var_scale, width=7,
                             values=("Auto", "1", "10", "100", "1000"))
        scale.pack(side="left", padx=(px(4), px(12)))
        for event in ("<<ComboboxSelected>>", "<Return>"):
            scale.bind(event, lambda _e: self.redraw_view())
        self.var_labels = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Labels", variable=self.var_labels,
                        command=self.redraw_view).pack(side="left")

        self.view_fig = Figure(figsize=(6, 5), dpi=100)
        self.view_canvas = FigureCanvasTkAgg(self.view_fig, master=frame)
        bottom = ttk.Frame(frame)
        bottom.pack(side="bottom", fill="x", pady=(px(4), 0))
        # The view buttons are packed before the toolbar, so they keep their space.
        for name in reversed(list(plots.VIEWS)):
            ttk.Button(bottom, text=name, width=6,
                       command=lambda n=name: self.redraw_view(preset=n)).pack(
                side="right", padx=(px(2), 0))
        ttk.Label(bottom, text="View").pack(side="right", padx=(px(8), px(4)))
        toolbar = NavigationToolbar2Tk(self.view_canvas, bottom, pack_toolbar=False)
        toolbar.update()
        toolbar.pack(side="left", fill="x", expand=True)
        self.view_canvas.get_tk_widget().pack(side="top", fill="both", expand=True)

    def _build_results_tab(self):
        px = self.px
        frame = ttk.Frame(self.outputs, padding=px(4))
        self.outputs.add(frame, text="Results")
        top = ttk.Frame(frame)
        top.pack(fill="x", pady=(0, px(4)))
        ttk.Button(top, text="Export to CSV…", command=self.export_results).pack(side="right")
        self.results_nb = ttk.Notebook(frame)
        self.results_nb.pack(fill="both", expand=True)
        holder = ttk.Frame(self.results_nb)
        self.summary = tk.Text(holder, wrap="word", relief="flat", borderwidth=0, padx=px(12),
                               pady=px(10), font=tkfont.nametofont("TkDefaultFont"),
                               background="#ffffff", foreground=plots.INK, height=10,
                               spacing1=px(1), spacing3=px(2))
        self.summary.tag_configure("heading", font=self.bold, spacing1=px(6))
        down = ttk.Scrollbar(holder, command=self.summary.yview)
        self.summary.configure(yscrollcommand=down.set)
        down.pack(side="right", fill="y")
        self.summary.pack(fill="both", expand=True)
        self.results_nb.add(holder, text="Summary")

    def _build_diagram_tab(self):
        px = self.px
        frame = ttk.Frame(self.outputs, padding=px(4))
        self.outputs.add(frame, text="Member diagrams")
        top = ttk.Frame(frame)
        top.pack(fill="x", pady=(0, px(4)))
        ttk.Label(top, text="Member").pack(side="left")
        self.var_member = tk.StringVar()
        self.member_box = ttk.Combobox(top, textvariable=self.var_member, state="readonly",
                                       width=8)
        self.member_box.pack(side="left", padx=(px(4), px(12)))
        self.member_box.bind("<<ComboboxSelected>>", lambda _e: self.redraw_diagrams())
        ttk.Label(top, style="Hint.TLabel",
                  text="Forces in the member's own axes; x runs from its start node. N > 0 is "
                       "tension. Point at a chart to read values.").pack(side="left")
        self.diagram_fig = Figure(figsize=(7, 5), dpi=100)
        self.diagram_canvas = FigureCanvasTkAgg(self.diagram_fig, master=frame)
        self.diagram_canvas.get_tk_widget().pack(fill="both", expand=True)
        self.diagram_canvas.mpl_connect("motion_notify_event", self._hover)
        self.diagram_canvas.mpl_connect("figure_leave_event", lambda _e: self._hover(None))

    def _bind_keys(self):
        keys = {
            "<Control-n>": self.new, "<Control-o>": self.open, "<Control-s>": self.save,
            "<Control-S>": self.save_as, "<F5>": self.run_analysis,
            "<F1>": lambda: self._show_text("Quick start", QUICK_START),
        }
        for key, action in keys.items():
            self.root.bind_all(key, lambda _e, act=action: act())

    def _guard_wheels(self, widget):
        """Let the mouse wheel change a spinbox or drop-down only after it is clicked into.

        Tk turns them whenever the pointer is over them, so scrolling past the
        toolbar would quietly change the model and clear the results.
        """
        for child in widget.winfo_children():
            if child.winfo_class() in ("TSpinbox", "TCombobox"):
                def guard(_event, box=child):
                    return None if self._has_focus(box) else "break"
                for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                    child.bind(sequence, guard, add="+")
            self._guard_wheels(child)

    @staticmethod
    def _has_focus(widget):
        return widget.tk.call("focus") == str(widget)

    def status(self, text):
        self.status_var.set(text)

    def _update_title(self):
        name = self.path.name if self.path else self.project.title
        self.root.title(f"{'• ' if self.dirty else ''}{name} — Flexus")

    # ---- project state ------------------------------------------------------------------
    # The session holds the project, its file and its results. The window and its editors
    # read them by these names.
    @property
    def project(self):
        return self.session.project

    @property
    def results(self):
        return self.session.results

    @property
    def path(self):
        return self.session.path

    @property
    def dirty(self):
        return self.session.dirty

    def load_project(self, project, path):
        self.session.load(project, path)
        self._show_loaded()

    def _show_loaded(self):
        """Show the session's project afresh, as just opened or started."""
        self.highlight = None
        self.var_show.set(MODEL)
        self.pending_view = "Front" if self.project.settings.planar else "3D"
        for tab in self.editors:
            tab.reset()
        self._sync_settings()
        self._update_title()
        self._show_results()

    def project_changed(self, message=""):
        """Call after any edit: results no longer match the model, so they are cleared."""
        had_results = self.session.mark_changed()
        for tab in self.editors:
            tab.refresh()
        self._sync_settings()
        self._update_title()
        self._show_results()
        if had_results:
            message += (" " if message else "") + ("The results were cleared. Press Run "
                                                   "analysis (F5) to update them.")
        if message:
            self.status(message)

    def _sync_settings(self):
        s = self.project.settings
        self.var_planar.set(s.planar)
        self.var_self_weight.set(s.self_weight)
        self.var_elements.set(str(s.elements_per_member))
        self.var_modes.set(str(s.modes))

    def _settings_changed(self, _event=None):
        """Take in the toolbar settings. Returns False, and undoes the edit, if one is invalid."""
        s = self.project.settings
        try:
            elements, modes = int(self.var_elements.get()), int(self.var_modes.get())
            if not (1 <= elements <= MAX_ELEMENTS and 1 <= modes <= MAX_MODES):
                raise ValueError
        except ValueError:
            self._sync_settings()
            self.status(f"Elements per member must be a whole number from 1 to {MAX_ELEMENTS}, "
                        f"and modes from 1 to {MAX_MODES}.")
            return False
        new = (self.var_planar.get(), self.var_self_weight.get(), elements, modes)
        if new != (s.planar, s.self_weight, s.elements_per_member, s.modes):
            if self._busy():  # the analysis running uses the settings it started with
                self._sync_settings()
                return False
            if new[0] != s.planar:
                self.pending_view = "Front" if new[0] else "3D"
            s.planar, s.self_weight, s.elements_per_member, s.modes = new
            self.project_changed("Analysis settings changed.")
        return True

    def set_highlight(self, kind, key):
        new = None if kind is None or key is None else (kind, key)
        if new == self.highlight:
            return
        self.highlight = new
        r = self.results
        if kind == "member" and r is not None and r.static is not None:
            self.var_member.set(str(key))
            self.redraw_diagrams()
        if self.var_show.get() == MODEL:
            self.redraw_view()

    def _input_tab_changed(self, _event=None):
        tab = self.editors[self.inputs.index("current")]
        self.set_highlight(*tab.current_highlight())

    # ---- files ----------------------------------------------------------------------------
    def _confirm_discard(self):
        if not self.dirty:
            return True
        answer = messagebox.askyesnocancel("Unsaved changes",
                                           "Save the changes to this project first?",
                                           parent=self.root)
        if answer is None:
            return False
        return self.save() if answer else True

    def _busy(self):
        """Whether an analysis is running, and if so, say that it is."""
        if self.job is None:
            return False
        self.status("An analysis is running. Wait for it to finish, or cancel it.")
        self._raise_progress()
        return True

    def new(self):
        if self._busy():
            return
        if self._confirm_discard():
            self.load_project(templates.blank(), None)
            self.status("New project. Start by adding nodes on the Nodes tab.")

    def new_example(self, name):
        if self._busy():
            return
        if self._confirm_discard():
            self.load_project(templates.EXAMPLES[name](), None)
            self.status(f"Loaded the “{name}” example. Press Run analysis (F5) to solve it.")

    def open(self, path=None):
        if self._busy():
            return
        if path is None:
            if not self._confirm_discard():
                return
            path = filedialog.askopenfilename(parent=self.root, title="Open project",
                                              filetypes=FILE_TYPES)
            if not path:
                return
        try:
            self.session.open(path)
        except (OSError, ProjectError) as exc:
            messagebox.showerror("Couldn't open the project", str(exc), parent=self.root)
            return
        self._show_loaded()
        self.status(f"Opened {path}")

    def save(self):
        if self.path is None:
            return self.save_as()
        return self._save(self.session.save)

    def save_as(self):
        if self._busy():
            return False
        stem = re.sub(r'[\\/:*?"<>|]+', "-", self.project.title).strip() or "frame"
        path = filedialog.asksaveasfilename(parent=self.root, title="Save project as",
                                            defaultextension=".json", filetypes=FILE_TYPES,
                                            initialfile=f"{stem}.json")
        if not path:
            return False
        return self._save(lambda: self.session.save_as(path))

    def _save(self, save):
        try:
            save()
        except OSError as exc:
            messagebox.showerror("Couldn't save", f"The project couldn't be saved:\n\n{exc}",
                                 parent=self.root)
            return False
        self._update_title()
        self.status(f"Saved {self.path}")
        return True

    def export_results(self):
        if self.results is None:
            messagebox.showinfo("Export results", "Run the analysis first, then export its "
                                "results.", parent=self.root)
            return
        stem = re.sub(r'[\\/:*?"<>|]+', "-", self.project.title).strip() or "frame"
        path = filedialog.asksaveasfilename(parent=self.root, title="Export results",
                                            defaultextension=".csv",
                                            filetypes=[("CSV for Excel", "*.csv")],
                                            initialfile=f"{stem} results.csv")
        if not path:
            return
        try:
            reports.write_csv(self.results, self.project, path)
        except OSError as exc:
            messagebox.showerror("Couldn't export", str(exc), parent=self.root)
            return
        self.status(f"Results saved to {path}")

    def quit(self):
        if self.job is not None:
            if not messagebox.askyesno("Analysis running", "An analysis is running. Stop it "
                                       "and close Flexus?", parent=self.root):
                return
            self._stop_waiting()  # so that the project can still be saved, below
        if self._confirm_discard():
            self.root.destroy()

    # ---- analysis -------------------------------------------------------------------------
    def run_analysis(self):
        if self.job is not None:  # one at a time: asking again shows the one running
            self._raise_progress()
            return
        # A number typed into the toolbar counts even if Enter wasn't pressed.
        if not self._settings_changed():
            return
        self.status("Running the analysis…")
        self.root.configure(cursor="watch")
        self.root.update_idletasks()
        try:  # the runner copies the project, so editing it later can't touch the job
            handle = self.runner.submit(reports.analyze, self.project)
        finally:
            self.root.configure(cursor="")
        self.job = _Job(handle, self.session.revision, time.monotonic())
        self._poll_job()  # a job that is already done is shown at once

    def cancel_analysis(self):
        """Stop the running analysis at the next point where it can stop."""
        job = self.job
        if job is None or job.stopping:
            return
        job.stopping = True
        job.handle.cancel()
        self.status("Stopping the analysis…")
        self._show_stopping()

    def _show_stopping(self):
        if self.progress_window is not None:
            self.progress_stage.set("Stopping at the next point where the analysis can…")
            self.progress_cancel.state(["disabled"])

    def _stop_waiting(self):
        """Cancel the running analysis and stop waiting for it, so the window is free at once.
        Its thread ends by itself at its next safe point; gui.main doesn't wait for it."""
        job, self.job = self.job, None
        if job is None:
            return
        job.handle.cancel()
        if self._poll_after is not None:
            self.root.after_cancel(self._poll_after)
            self._poll_after = None
        self._close_progress()
        self.status("The analysis was stopped.")

    def _poll_job(self):
        self._poll_after = None
        job = self.job
        if job is None:
            return
        ends = [e for e in job.handle.poll() if e.kind in ("done", "failed", "cancelled")]
        if ends:  # other kinds of event, which later runners may send, don't end the job
            self._job_ended(job, ends[-1])
            return
        if self.progress_window is None and time.monotonic() - job.started >= PROGRESS_DELAY:
            self._open_progress()
        if self.progress_window is not None and not job.stopping:
            message = job.handle.progress[1]
            self.progress_stage.set(message or "Starting…")
        self._poll_after = self.root.after(POLL_MS, self._poll_job)

    def _open_progress(self):
        win = self.progress_window = tk.Toplevel(self.root)
        win.title("Running the analysis")
        win.transient(self.root)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.cancel_analysis)
        frame = ttk.Frame(win, padding=self.px(16))
        frame.pack(fill="both", expand=True)
        self.progress_stage = tk.StringVar(win, value="Starting…")
        ttk.Label(frame, textvariable=self.progress_stage).pack(anchor="w")
        bar = ttk.Progressbar(frame, mode="indeterminate", length=self.px(340))
        bar.pack(fill="x", pady=self.px(10))
        bar.start(15)
        ttk.Label(frame, text="Cancel stops the analysis at the next point where it can. "
                  "Solving the equations of a large model can't be stopped part-way.",
                  wraplength=self.px(340), justify="left").pack(anchor="w")
        self.progress_cancel = ttk.Button(frame, text="Cancel", command=self.cancel_analysis)
        self.progress_cancel.pack(anchor="e", pady=(self.px(12), 0))
        try:  # keep the person from editing the project while it is being solved
            win.grab_set()
        except tk.TclError:  # X11 refuses the grab to a window that isn't shown yet
            pass
        win.focus_set()  # keys go to the progress window, not to the editors behind it
        if self.job is not None and self.job.stopping:
            self._show_stopping()

    def _raise_progress(self):
        if self.progress_window is not None:
            self.progress_window.lift()
            self.progress_window.focus_set()

    def _close_progress(self):
        if self.progress_window is not None:
            self.progress_window.destroy()
            self.progress_window = None

    def _destroyed(self, event):
        if event.widget is self.root:  # stop polling a window that is gone, and its analysis
            if self._poll_after is not None:
                self.root.after_cancel(self._poll_after)
                self._poll_after = None
            if self.job is not None:
                self.job.handle.cancel()
                self.job = None

    def _job_ended(self, job, event):
        self.job = None
        self._close_progress()
        if event.kind == "cancelled":
            self.status("The analysis was stopped.")
            return
        if event.kind == "failed":
            if isinstance(event.error, ProjectError):
                self.status("The analysis didn't run. The message says what to fix.")
                messagebox.showerror("Can't run the analysis", str(event.error),
                                     parent=self.root)
            else:  # a solver bug shouldn't close the app
                print(event.details, end="", file=sys.stderr)
                self.status("The analysis failed.")
                messagebox.showerror("Unexpected error", "Something went wrong inside the solver:"
                                     f"\n\n{type(event.error).__name__}: {event.error}",
                                     parent=self.root)
            return
        results = event.result
        if not self.session.accept_results(results, job.revision):
            self.status("The project changed while the analysis ran, so its results were "
                        "dropped. Press Run analysis (F5) to solve it again.")
            return
        if self.var_show.get() == MODEL:
            self.var_show.set(DEFLECTED)
        self._show_results()
        done = [name for name, part in (("static", results.static),
                                        ("natural frequencies", results.modal),
                                        ("buckling", results.buckling)) if part is not None]
        notes = len(results.notes)
        self.status(f"Analysis finished: {', '.join(done)}."
                    + (f" See Results ▸ Summary for {notes} note{'s' if notes > 1 else ''}."
                       if notes else ""))

    def _views_available(self):
        r = self.results
        views = [MODEL]
        if r is not None and r.static is not None:
            views += [DEFLECTED, STRESS]
        if r is not None and r.modal is not None:
            views.append(MODES)
        if r is not None and r.buckling is not None:
            views.append(BUCKLING)
        return views

    def _show_results(self):
        r = self.results
        self.summary.configure(state="normal")
        self.summary.delete("1.0", "end")
        if r is None:
            self.summary.insert("end", "Press Run analysis (F5) to see results here.")
        else:
            for line in reports.summary(r, self.project):
                self.summary.insert("end", line + "\n", ("heading",) if line.isupper() else ())
        self.summary.configure(state="disabled")

        for frame in self.result_frames:
            self.results_nb.forget(frame)
            frame.destroy()
        self.result_frames = []
        if r is not None:
            for table in reports.tables(r, self.project):
                self.result_frames.append(self._add_table(table))

        views = self._views_available()
        self.show_box.configure(values=views)
        if self.var_show.get() not in views:
            self.var_show.set(MODEL)
        self._update_mode_choices()
        self.redraw_view()
        self.redraw_diagrams()

    def _add_table(self, table):
        px = self.px
        frame = ttk.Frame(self.results_nb, padding=px(4))
        if table.note:
            ttk.Label(frame, text=table.note, style="Hint.TLabel").pack(anchor="w",
                                                                        pady=(0, px(4)))
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True)
        ids = [f"c{i}" for i in range(len(table.columns))]
        tree = ttk.Treeview(holder, columns=ids, show="headings")
        font = tkfont.nametofont("TkHeadingFont")
        for i, (cid, heading) in enumerate(zip(ids, table.columns, strict=True)):
            anchor = "center" if i == 0 else "e"
            width = max(font.measure(heading) + px(22), px(64))
            tree.heading(cid, text=heading, anchor=anchor)
            tree.column(cid, width=width, minwidth=width, anchor=anchor, stretch=True)
        tree.tag_configure("total", font=self.bold)
        for row in table.rows:
            tree.insert("", "end", values=[row[0], *(units.fmt(v) for v in row[1:])],
                        tags=("total",) if row[0] == "Total" else ())
        down = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
        across = ttk.Scrollbar(holder, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=down.set, xscrollcommand=across.set)
        tree.grid(row=0, column=0, sticky="nsew")
        down.grid(row=0, column=1, sticky="ns")
        across.grid(row=1, column=0, sticky="ew")
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self.results_nb.add(frame, text=table.title)
        return frame

    # ---- 3D view ---------------------------------------------------------------------------
    def _show_changed(self):
        self._update_mode_choices()
        self.redraw_view()

    def _update_mode_choices(self):
        r, show = self.results, self.var_show.get()
        if show == MODES and r is not None and r.modal is not None:
            labels = [f"{k}: {units.fmt(f)} Hz" for k, f in enumerate(r.modal.frequencies, 1)]
        elif show == BUCKLING and r is not None and r.buckling is not None:
            labels = [f"{k}: factor {units.fmt(f)}"
                      for k, f in enumerate(r.buckling.factors, 1)]
        else:
            labels = []
        self.mode_box.configure(values=labels, state="readonly" if labels else "disabled")
        if not labels:
            self.var_mode.set("")
        elif self.var_mode.get() not in labels:
            self.var_mode.set(labels[0])

    def _mode_index(self):
        labels = list(self.mode_box.cget("values"))
        return labels.index(self.var_mode.get()) if self.var_mode.get() in labels else 0

    def _current_view(self):
        for ax in self.view_fig.axes:
            if hasattr(ax, "elev"):
                return (ax.elev, ax.azim)
        return plots.VIEWS["Front" if self.project.settings.planar else "3D"]

    def _exaggeration(self, peak, mesh):
        size = plots.span(mesh.model.nodes.values())
        auto = float(f"{0.12 * size / peak:.2g}") if peak > 0 else 1.0
        text = self.var_scale.get().strip()
        if text.lower() in ("", "auto"):
            return auto
        try:
            value = float(text)
        except ValueError:
            value = 0.0
        if value > 0:
            return value
        self.var_scale.set("Auto")
        return auto

    def redraw_view(self, preset=None):
        if preset is None and self.pending_view is not None:
            preset = self.pending_view
        self.pending_view = None
        view = plots.VIEWS[preset] if preset else self._current_view()
        r, show, fig = self.results, self.var_show.get(), self.view_fig
        try:
            if show == DEFLECTED and r is not None and r.static is not None:
                vectors = r.static.displacements
                peak = max(np.linalg.norm(v[:3]) for v in vectors.values())
                scale = self._exaggeration(peak, r.mesh)
                title = f"Deflected shape, movements drawn {units.fmt(scale)}× actual size"
                plots.draw_shape(fig, self.project, r.mesh, vectors, view, title, scale,
                                 "Movement (mm)", 1e3)
            elif show == STRESS and r is not None and r.static is not None:
                plots.draw_stress(fig, self.project, r.mesh, r.static, view)
            elif show in (MODES, BUCKLING) and r is not None and (
                    r.modal if show == MODES else r.buckling) is not None:
                part = r.modal if show == MODES else r.buckling
                k = self._mode_index()
                vectors = part.shapes[k]
                if show == MODES:
                    title = f"Mode {k + 1}: {units.fmt(part.frequencies[k])} Hz"
                else:
                    title = f"Buckling mode {k + 1}: load factor {units.fmt(part.factors[k])}"
                peak = max(np.linalg.norm(v[:3]) for v in vectors.values())
                turn = max(np.linalg.norm(v[3:]) for v in vectors.values())
                if peak <= 1e-6 * turn * plots.span(r.mesh.model.nodes.values()):
                    # Scaling round-off up to full size would draw nonsense.
                    title += " (members twist; the nodes don't move)"
                    vectors = {n: 0.0 * v for n, v in vectors.items()}
                else:
                    vectors = {n: v / peak for n, v in vectors.items()}
                plots.draw_shape(fig, self.project, r.mesh, vectors, view, title,
                                 self._exaggeration(1.0, r.mesh), "Relative movement", 1.0)
            else:
                plots.draw_model(fig, self.project, view, self.var_labels.get(), self.highlight)
        except Exception as exc:  # a drawing problem shouldn't take the app down
            traceback.print_exc()
            plots.draw_message(fig, f"This view couldn't be drawn:\n{exc}")
        self.view_canvas.draw_idle()

    # ---- member diagrams ---------------------------------------------------------------------
    def redraw_diagrams(self):
        ids = [str(m) for m in self.project.members]
        self.member_box.configure(values=ids)
        if self.var_member.get() not in ids:
            self.var_member.set(ids[0] if ids else "")
        r = self.results
        if r is not None and r.static is not None and ids:
            mid = int(self.var_member.get())
            m = self.project.members[mid]
            self.readouts = plots.draw_diagrams(
                self.diagram_fig, r.static.diagrams[mid],
                f"Member {mid}: node {m.start} → node {m.end}, {units.fmt(r.mesh.lengths[mid])} m",
                f"Distance from node {m.start} (m)")
        else:
            self.readouts = {}
            plots.draw_message(self.diagram_fig, "Press Run analysis (F5) to see the forces "
                                                 "along each member.")
        self.diagram_canvas.draw_idle()

    def _hover(self, event):
        changed = False
        for ax, ro in self.readouts.items():
            active = event is not None and event.inaxes is ax and event.xdata is not None
            if active:
                y = float(np.interp(event.xdata, ro.x, ro.y))
                ro.line.set_xdata([event.xdata, event.xdata])
                ro.text.set_text(f"x = {units.fmt(event.xdata, 3)} m\n{units.fmt(y)} {ro.unit}")
            if active or ro.line.get_visible():
                ro.line.set_visible(active)
                ro.text.set_visible(active)
                changed = True
        if changed:
            self.diagram_canvas.draw_idle()

    # ---- help --------------------------------------------------------------------------------
    def _show_text(self, title, text):
        px = self.px
        window = tk.Toplevel(self.root)
        window.title(title)
        window.transient(self.root)
        window.geometry(f"{px(680)}x{px(520)}")
        box = tk.Text(window, wrap="word", relief="flat", padx=px(16), pady=px(12),
                      font=tkfont.nametofont("TkDefaultFont"), background="#ffffff",
                      foreground=plots.INK, spacing3=px(3))
        box.tag_configure("heading", font=self.bold, spacing1=px(8))
        for line in text.splitlines():
            heading = bool(line) and len(line) < 40 and line[0] not in "0123456789•"
            box.insert("end", line + "\n", ("heading",) if heading else ())
        box.configure(state="disabled")
        ttk.Button(window, text="Close", command=window.destroy).pack(side="bottom",
                                                                    pady=px(8))
        box.pack(fill="both", expand=True)
        window.bind("<Escape>", lambda _e: window.destroy())

    def show_about(self):
        messagebox.showinfo(
            "About Flexus",
            f"Flexus {__version__}\n\nA small 3D beam finite element solver, checked against "
            f"closed-form results, with this desktop app on top.\n\n{REPO_URL}\n\nMIT licence.",
            parent=self.root)
