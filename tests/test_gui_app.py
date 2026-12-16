"""Drive the desktop window the way a person would: fill in forms, solve, read results.

Skipped where there is no display (as on CI) or no matplotlib.
"""

import pytest

pytest.importorskip("matplotlib")
tk = pytest.importorskip("tkinter")

from tkinter import filedialog, messagebox  # noqa: E402

from flexus.app import reports, templates  # noqa: E402
from flexus.gui import editors  # noqa: E402
from flexus.io import native_json  # noqa: E402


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


@pytest.fixture
def app(root, monkeypatch):
    dialogs = []
    for name in ("showerror", "showinfo"):
        monkeypatch.setattr(messagebox, name, lambda *a, _n=name, **k: dialogs.append((_n, a)))
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(editors.Editor, "bell", lambda self: None)
    from flexus.gui.app import App

    window = tk.Toplevel(root)
    window.withdraw()
    app = App(window)
    app.dialogs = dialogs
    yield app
    window.destroy()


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
