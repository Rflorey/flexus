"""Drive the desktop window the way a person would: fill in forms, solve, read results.

Skipped where there is no display (as on CI) or no matplotlib.
"""

import gc

import pytest

pytest.importorskip("matplotlib")
tk = pytest.importorskip("tkinter")

from tkinter import filedialog, messagebox  # noqa: E402

from flexus.app import reports, templates  # noqa: E402
from flexus.app.jobs import InlineJobRunner, JobEvent  # noqa: E402
from flexus.core.model.project import LoadCase, MemberLoad, ProjectError  # noqa: E402
from flexus.gui import editors  # noqa: E402
from flexus.io import native_json  # noqa: E402
from test_envelopes import STRENGTH, bridge  # noqa: E402


@pytest.fixture(scope="module")
def root():
    # One Tk for the whole module: starting Tk over and over is itself flaky on Windows.
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    root.withdraw()
    yield root
    root.destroy()


class ManualHandle:
    """A job that makes progress, and ends, when the test says so."""

    def __init__(self):
        self.progress = (None, "")
        self.ended = []
        self.cancelled = False
        self.finished = False

    def poll(self):
        events, self.ended = self.ended, []
        self.finished = self.finished or bool(events)
        return events

    def cancel(self):
        self.cancelled = True


class ManualRunner:
    """Takes jobs, and leaves the test to end them."""

    def __init__(self):
        self.jobs = []

    def submit(self, fn, /, *args, **kwargs):
        handle = ManualHandle()
        self.jobs.append((handle, fn, args))
        return handle


def make_app(root, monkeypatch, runner):
    dialogs, errors = [], []
    for name in ("showerror", "showinfo"):
        monkeypatch.setattr(messagebox, name, lambda *a, _n=name, **k: dialogs.append((_n, a)))
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(editors.Editor, "bell", lambda self: None)
    # An exception in a Tk callback goes to the root's handler: make it fail the test.
    monkeypatch.setattr(root, "report_callback_exception", lambda *exc: errors.append(exc))
    from flexus.gui.app import App

    window = tk.Toplevel(root)
    window.withdraw()
    app = App(window, runner=runner)
    app.dialogs, app.errors = dialogs, errors
    return app


def close(app):
    app.root.destroy()
    gc.collect()  # free Tk objects here, on the main thread
    assert not app.errors, app.errors


@pytest.fixture
def app(root, monkeypatch):
    app = make_app(root, monkeypatch, InlineJobRunner())  # each analysis is done at once
    yield app
    close(app)


@pytest.fixture
def manual(root, monkeypatch):
    runner = ManualRunner()
    app = make_app(root, monkeypatch, runner)
    app.runner_jobs = runner.jobs
    yield app
    close(app)


def tab(app, cls):
    return next(t for t in app.editors if isinstance(t, cls))


def fill(editor, **values):
    for name, value in values.items():
        editor.set(name, value)


def select(app, editor, key):
    iid = next(i for i, k in editor.keys.items() if k == key)
    editor.tree.selection_set(iid)
    app.root.update()


def test_build_and_solve_a_cantilever_through_the_forms(app):
    nodes = tab(app, editors.NodesTab)
    fill(nodes, id="1", x="0", y="0", z="0")
    nodes.on_add()
    fill(nodes, x="3")  # the form has moved on to node 2
    nodes.on_add()
    assert app.project.nodes == {1: (0.0, 0.0, 0.0), 2: (3.0, 0.0, 0.0)}

    members = tab(app, editors.MembersTab)
    fill(members, start="1", end="2")
    members.on_add()
    supports = tab(app, editors.SupportsTab)
    fill(supports, node="1")  # all six boxes start ticked
    supports.on_add()
    loads = tab(app, editors.NodeLoadsTab)
    fill(loads, node="2", fz="-10")
    loads.on_add()
    app.var_planar.set(True)
    app._settings_changed()
    assert app.dirty and app.project.settings.planar

    app.run_analysis()
    assert app.dialogs == []
    assert app.results.static.displacements[2][2] == pytest.approx(-6.75e-3, rel=1e-9)
    titles = [app.results_nb.tab(t, "text") for t in app.results_nb.tabs()]
    assert titles == ["Summary", "Displacements", "Reactions", "Member forces",
                      "Natural frequencies"]
    for show in app.show_box.cget("values"):
        app.var_show.set(show)
        app._show_changed()
        app.root.update()
    app.redraw_diagrams()
    ax = next(iter(app.readouts))
    app._hover(type("Event", (), {"inaxes": ax, "xdata": 1.5})())
    assert app.readouts[ax].text.get_visible()

    # Changing the model clears results that no longer match it.
    select(app, nodes, 2)
    fill(nodes, x="4")
    nodes.on_update()
    assert app.project.nodes[2] == (4.0, 0.0, 0.0)
    assert app.results is None and "cleared" in app.status_var.get()


def test_form_errors_are_shown_and_change_nothing(app):
    nodes = tab(app, editors.NodesTab)
    fill(nodes, id="1", x="0", y="0", z="0")
    nodes.on_add()
    fill(nodes, id="1", x="abc")
    nodes.on_add()
    assert "X must be a number" in nodes.message.cget("text")
    fill(nodes, x="5")
    nodes.on_add()
    assert "already exists" in nodes.message.cget("text")
    assert list(app.project.nodes) == [1]


def test_analysis_problems_open_a_dialog(app):
    app.run_analysis()  # an empty project
    assert app.dialogs and "Add at least one member" in app.dialogs[0][1][1]
    assert app.results is None


def test_examples_save_and_open(app, tmp_path, monkeypatch):
    app.new_example("3D frame")
    app.run_analysis()
    assert app.results.buckling is not None
    path = tmp_path / "frame.json"
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda *a, **k: str(path))
    assert app.save() and not app.dirty  # a new project: Save asks where, as Save As does
    assert app.root.title() == "frame.json — Flexus" and app.project.title == "frame"
    saved = native_json.to_dict(app.project)
    app.new_example("Cantilever beam")
    app.open(path)
    assert native_json.to_dict(app.project) == saved
    assert app.root.title() == "frame.json — Flexus" and app.results is None
    nodes = tab(app, editors.NodesTab)
    assert len(nodes.tree.get_children()) == len(app.project.nodes)


def test_a_failed_save_as_leaves_the_window_as_it_was(app, tmp_path, monkeypatch):
    app.new_example("Cantilever beam")
    app.project_changed("Edited.")
    title = app.root.title()
    target = tmp_path / "missing" / "beam.json"  # a folder that isn't there
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda *a, **k: str(target))
    assert app.save_as() is False
    assert app.dialogs[-1][0] == "showerror" and "couldn't be saved" in app.dialogs[-1][1][1]
    assert app.path is None and app.project.title == "Cantilever beam" and app.dirty
    assert app.root.title() == title


def test_results_export_to_csv(app, tmp_path, monkeypatch):
    app.new_example("Portal frame (2D)")
    app.export_results()  # nothing solved yet
    assert app.dialogs[-1][0] == "showinfo" and "Run the analysis first" in app.dialogs[-1][1][1]
    app.run_analysis()
    exported = tmp_path / "exported.csv"
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda *a, **k: str(exported))
    app.export_results()
    reports.write_csv(app.results, app.project, tmp_path / "direct.csv")
    assert exported.read_bytes() == (tmp_path / "direct.csv").read_bytes()


def test_an_envelope_shows_its_tables_and_summary_and_the_model_alone(manual, capsys):
    """This window draws the results of one set of loads: those of an envelope of combinations
    are in its tables."""
    manual.load_project(bridge(1), None)
    manual.run_analysis()
    handle, _, _ = manual.runner_jobs[-1]
    handle.ended.append(JobEvent("done", reports.analyze(manual.project, loads=STRENGTH)))
    manual._poll_job()
    assert manual.status_var.get().startswith("Analysis finished: static, natural frequencies, "
                                              "buckling.")
    assert manual.var_show.get() == "Model"
    assert list(manual.show_box.cget("values")) == ["Model", "Mode shapes"]
    titles = [manual.results_nb.tab(i, "text") for i in manual.results_nb.tabs()]
    assert titles == ["Summary", "Displacements", "Reactions", "Member forces",
                      "Natural frequencies", "Buckling"]
    assert "an envelope of 10 combinations" in manual.summary.get("1.0", "end")
    select(manual, tab(manual, editors.MembersTab), 7)  # its diagrams would show now
    [words] = [text.get_text() for text in manual.diagram_fig.texts]
    assert words.startswith("These are the results of an envelope of load combinations.")
    for name in ("Deflected shape", "Stress", "Buckling shapes"):  # drawn as the model
        manual.var_show.set(name)
        manual._show_changed()
    assert capsys.readouterr().err == ""


def test_material_presets_fill_the_form(app):
    materials = tab(app, editors.MaterialsTab)
    for name, preset in templates.MATERIALS.items():
        materials.set("preset", name)
        materials._use_preset()
        materials.on_add()
        added = app.project.materials[name]
        assert (added.E, added.nu, added.rho) == pytest.approx((preset.E, preset.nu, preset.rho))


def test_toolbar_numbers_count_without_pressing_enter(app):
    app.new_example("Cantilever beam")
    app.var_elements.set("3")  # typed, then straight to Run analysis
    app.run_analysis()
    assert app.project.settings.elements_per_member == 3
    assert app.results.mesh.element_count == 3
    app.var_elements.set("lots")
    app.run_analysis()
    assert app.results is not None and app.var_elements.get() == "3"
    assert "whole number from 1 to" in app.status_var.get()


def test_scrolling_past_a_box_does_not_change_it(app, monkeypatch):
    def boxes(widget):
        for child in widget.winfo_children():
            yield child
            yield from boxes(child)

    spinbox = next(w for w in boxes(app.root) if w.winfo_class() == "TSpinbox"
                   and str(w.cget("textvariable")) == str(app.var_elements))
    spinbox.event_generate("<MouseWheel>", delta=120, when="now")
    assert app.var_elements.get() == "8" and not app.dirty
    # A hidden test window can't take keyboard focus, so stand in for a click into the box.
    monkeypatch.setattr(app, "_has_focus", lambda widget: widget is spinbox)
    spinbox.event_generate("<MouseWheel>", delta=120, when="now")
    assert app.var_elements.get() == "9" and app.project.settings.elements_per_member == 9


def test_deleting_a_node_asks_then_cascades(app):
    app.new_example("Portal frame (2D)")
    nodes = tab(app, editors.NodesTab)
    select(app, nodes, 2)
    nodes.on_delete()
    assert 2 not in app.project.nodes
    assert sorted(app.project.members) == [3]


def test_with_several_load_cases_the_load_tabs_are_the_current_ones(app, monkeypatch):
    app.new_example("Portal frame (2D)")
    project = app.project
    project.current_case = project.add_load_case(
        LoadCase("Wind", "wind", member_loads={1: MemberLoad(wx=2e3)}))
    app.load_project(project, None)
    at_nodes, on_members = tab(app, editors.NodeLoadsTab), tab(app, editors.MemberLoadsTab)
    assert at_nodes.keys == {} and list(on_members.keys.values()) == [1]
    select(app, on_members, 1)
    fill(on_members, wx="3")
    on_members.on_update()
    fill(at_nodes, node="3", fx="4")
    at_nodes.on_add()
    first, wind = project.load_cases.values()
    assert wind.member_loads == {1: MemberLoad(wx=3e3)} and wind.node_loads[3].fx == 4e3
    assert list(first.node_loads) == [2] and list(first.member_loads) == [2]

    # An analysis solves all of the load cases together, as Flexus did before it had them.
    app.run_analysis()
    pushed = -sum(r[0] for r in app.results.static.reactions.values())
    assert app.dialogs == [] and pushed == pytest.approx(10e3 + 4e3 + 3e3 * 4)

    # Deleting a member asks about its load in another load case too.
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda _title, text, **k: asked.append(text))
    members = tab(app, editors.MembersTab)
    select(app, members, 2)
    members.on_delete()
    assert asked == ["Member 2 has a load, which will be deleted too. Continue?"]
    assert 2 in project.members


# ---- analyses running in the background --------------------------------------------------

def solved(app):
    """The results of the analysis the window submitted last, worked out here."""
    _, fn, args = app.runner_jobs[-1]
    return fn(*args)


def test_an_analysis_runs_in_the_background(manual, monkeypatch):
    manual.new_example("Portal frame (2D)")
    manual.run_analysis()
    handle, fn, args = manual.runner_jobs[-1]
    assert fn is reports.analyze and manual.job is not None and manual.results is None
    assert manual.progress_window is None  # not for an analysis that ends at once
    assert manual._poll_after is not None  # it keeps checking on the job
    handle.progress = (None, "Static analysis: solving")
    monkeypatch.setattr(manual.job, "started", manual.job.started - 1)  # it is taking a while
    grabs, focused = [], []
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: grabs.append(self))
    monkeypatch.setattr(tk.Toplevel, "focus_set", lambda self: focused.append(self))
    manual._poll_job()
    win = manual.progress_window
    assert win is not None and grabs == [win]  # the progress window keeps the editors out
    assert win in focused  # and takes the keys
    assert manual.progress_stage.get() == "Static analysis: solving"
    handle.ended.append(JobEvent("done", solved(manual)))
    manual._poll_job()
    assert manual.job is None and manual.progress_window is None and not win.winfo_exists()
    assert manual.results.static is not None
    assert manual.status_var.get().startswith("Analysis finished")


def test_cancel_stops_the_analysis(manual, monkeypatch):
    manual.new_example("Cantilever beam")
    manual.run_analysis()
    handle = manual.runner_jobs[-1][0]
    monkeypatch.setattr(manual.job, "started", manual.job.started - 1)
    manual._poll_job()
    manual.cancel_analysis()
    assert handle.cancelled and manual.progress_cancel.instate(["disabled"])
    assert manual.status_var.get() == "Stopping the analysis…"
    stopping = manual.progress_stage.get()
    handle.progress = (None, "Static analysis: solving")
    manual._poll_job()
    assert manual.progress_stage.get() == stopping  # progress doesn't hide that it's stopping
    handle.ended.append(JobEvent("cancelled"))
    manual._poll_job()
    assert manual.job is None and manual.progress_window is None and manual.results is None
    assert manual.status_var.get() == "The analysis was stopped."


def test_closing_the_progress_window_cancels(manual, monkeypatch):
    manual.new_example("Cantilever beam")
    manual.run_analysis()
    handle = manual.runner_jobs[-1][0]
    monkeypatch.setattr(manual.job, "started", manual.job.started - 1)
    manual._poll_job()
    win = manual.progress_window
    win.tk.call(win.protocol("WM_DELETE_WINDOW"))  # what the title bar's close button does
    assert handle.cancelled


def test_a_progress_window_opened_while_stopping_says_so(manual, monkeypatch):
    manual.new_example("Cantilever beam")
    manual.run_analysis()
    manual.cancel_analysis()  # before the progress window has opened
    monkeypatch.setattr(manual.job, "started", manual.job.started - 1)
    manual._poll_job()
    assert manual.progress_stage.get().startswith("Stopping")
    assert manual.progress_cancel.instate(["disabled"])


def test_other_events_than_an_end_leave_the_analysis_running(manual):
    manual.new_example("Cantilever beam")
    manual.run_analysis()
    handle = manual.runner_jobs[-1][0]
    handle.ended.append(JobEvent("log", result="a line of progress"))
    manual._poll_job()
    assert manual.job is not None and manual.results is None
    handle.ended.append(JobEvent("done", solved(manual)))
    manual._poll_job()
    assert manual.job is None and manual.results is not None


def test_nothing_else_starts_while_an_analysis_runs(manual, tmp_path, monkeypatch):
    manual.new_example("Cantilever beam")
    project = manual.project
    native_json.save(templates.portal_frame(), tmp_path / "other.json")
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda *a, **k: str(tmp_path / "x.json"))
    manual.run_analysis()
    manual.run_analysis()  # F5 again
    manual.new()  # Ctrl+N
    manual.new_example("3D frame")
    manual.open(tmp_path / "other.json")  # Ctrl+O
    assert manual.save_as() is False  # Ctrl+Shift+S
    manual.var_elements.set("3")
    assert manual._settings_changed() is False  # the toolbar
    assert len(manual.runner_jobs) == 1 and manual.project is project
    assert manual.path is None and project.settings.elements_per_member != 3
    assert manual.var_elements.get() == str(project.settings.elements_per_member)
    assert "An analysis is running" in manual.status_var.get()
    manual.runner_jobs[0][0].ended.append(JobEvent("done", solved(manual)))
    manual._poll_job()
    assert manual.results is not None


def test_results_of_a_project_changed_meanwhile_are_dropped(manual):
    manual.new_example("Cantilever beam")
    manual.run_analysis()
    results = solved(manual)
    manual.project_changed("Edited.")
    manual.runner_jobs[-1][0].ended.append(JobEvent("done", results))
    manual._poll_job()
    assert manual.results is None and "changed while the analysis ran" in manual.status_var.get()


def test_a_failed_analysis_says_why(manual, capsys):
    manual.new_example("Cantilever beam")
    manual.run_analysis()
    manual.runner_jobs[-1][0].ended.append(
        JobEvent("failed", error=ProjectError("Add a support."), details="Traceback ...\n"))
    manual._poll_job()
    assert manual.dialogs[-1] == ("showerror", ("Can't run the analysis", "Add a support."))
    manual.run_analysis()
    manual.runner_jobs[-1][0].ended.append(
        JobEvent("failed", error=RuntimeError("a bug"), details="Traceback (most recent ...\n"))
    manual._poll_job()
    assert manual.dialogs[-1][1][0] == "Unexpected error" and "a bug" in manual.dialogs[-1][1][1]
    assert capsys.readouterr().err == "Traceback (most recent ...\n"
    assert manual.status_var.get() == "The analysis failed." and manual.results is None


def test_closing_during_an_analysis_asks_first(manual, monkeypatch):
    manual.new_example("Cantilever beam")
    manual.run_analysis()
    handle = manual.runner_jobs[-1][0]
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: False)
    manual.quit()
    assert manual.root.winfo_exists() and not handle.cancelled
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)  # don't save
    manual.root.destroy = lambda: setattr(manual, "closed", True)
    manual.quit()
    assert handle.cancelled and manual.closed
    del manual.root.destroy  # so the fixture closes the window for real


def stop_and_close(app, monkeypatch, save):
    """Close the window during a long analysis of a new, edited project: answer Yes to
    stopping the analysis, then ``save`` (True, False or None for Cancel) to saving it."""
    app.new_example("Cantilever beam")
    app.project_changed("Edited.")  # unsaved, and never saved to a file
    app.run_analysis()
    monkeypatch.setattr(app.job, "started", app.job.started - 1)
    app._poll_job()  # the progress window is open
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: save)
    app.root.destroy = lambda: setattr(app, "closed", True)
    app.quit()
    del app.root.destroy  # so the fixture closes the window for real
    return app.runner_jobs[-1][0]


def test_closing_during_an_analysis_can_save_a_new_project(manual, tmp_path, monkeypatch):
    path = tmp_path / "kept.json"
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda *a, **k: str(path))
    handle = stop_and_close(manual, monkeypatch, save=True)
    assert handle.cancelled and getattr(manual, "closed", False)
    assert native_json.load(path).title == manual.project.title


def test_cancelling_the_last_question_keeps_the_analysis_until_it_stops(manual, monkeypatch):
    handle = stop_and_close(manual, monkeypatch, save=None)
    assert handle.cancelled and not getattr(manual, "closed", False)
    assert manual.job is not None and manual.job.stopping  # still running until it stops
    assert manual.progress_cancel.instate(["disabled"])
    assert manual.status_var.get() == "Stopping the analysis…"
    manual.run_analysis()  # F5 shows the one running, rather than starting a second
    assert len(manual.runner_jobs) == 1
    handle.ended.append(JobEvent("cancelled"))
    manual._poll_job()
    assert manual.job is None and manual.status_var.get() == "The analysis was stopped."


def test_a_window_destroyed_another_way_cancels_its_analysis(root, monkeypatch):
    runner = ManualRunner()
    app = make_app(root, monkeypatch, runner)
    app.new_example("Cantilever beam")
    app.run_analysis()
    handle = runner.jobs[-1][0]
    app.root.destroy()
    assert handle.cancelled and app.job is None and app._poll_after is None
    gc.collect()
    assert not app.errors, app.errors
