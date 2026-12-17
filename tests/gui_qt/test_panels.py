"""The window's side panels and status bar: the Browser's rows of the model's parts, with
how many of each; Properties, with what the 3D view picked and what the results say of it;
and the status bar, which says what is selected and how long the analysis took."""

from flexus.app import templates
from flexus.core.model.project import MaterialDef, MemberDef, Project, SectionDef
from flexus.gui.qt.panels import part_counts, picked_titles
from flexus.gui.qt.window import seconds

from .edits import edit


def test_the_browser_counts_the_models_parts(window):
    window.new_example("3D frame")
    project = window.session.project
    counts = window.model_panel.counts()
    assert counts == part_counts(project)
    assert counts["Geometry"] == f"{len(project.members)} members · {len(project.nodes)} nodes"
    assert counts["Loads"] == f"{len(project.node_loads) + len(project.member_loads)} loads"
    assert list(counts) == ["Geometry", "Materials", "Sections", "Supports", "Connections",
                            "Loads"]


def test_part_counts_say_one_and_many_and_name_a_single_material():
    project = Project()
    project.nodes = {1: (0.0, 0.0, 0.0), 2: (3.0, 0.0, 0.0)}
    project.materials = {"S355 steel": MaterialDef(E=210e9, nu=0.3)}
    project.sections = {"Box": SectionDef(shape="rectangle", params={"b": 0.1, "h": 0.2})}
    project.members = {1: MemberDef(start=1, end=2, section="Box", material="S355 steel",
                                    releases="both")}
    counts = part_counts(project)
    assert counts["Geometry"] == "1 member · 2 nodes" and counts["Materials"] == "S355 steel"
    assert counts["Connections"] == "2 releases" and counts["Loads"] == "0 loads"


def test_picking_a_member_shows_it_in_properties_and_the_status_bar(window):
    window.new_example("Portal frame (2D)")
    panel = window.properties_panel
    assert panel.picked is None and panel.empty.isVisible() and not window.selected.isVisible()
    window.view.viewport.picked.emit(("member", 2))
    title, subtitle = picked_titles(("member", 2), window.session.project)
    assert panel.picked == ("member", 2) and panel.title.text() == title == "Member 2"
    assert panel.subtitle.text() == subtitle and " m · " in subtitle
    assert not panel.empty.isVisible() and panel.details.text() == ""  # no results yet
    assert window.selected.isVisible() and window.selected.text() == "1 member selected"
    window.view.viewport.picked.emit(("node", 1))
    assert panel.title.text() == "Node 1" and panel.subtitle.text().startswith("At (")
    assert window.selected.text() == "1 node selected"
    window.view.viewport.picked.emit(None)
    assert panel.picked is None and panel.empty.isVisible() and not window.selected.isVisible()


def test_after_a_run_properties_says_what_the_results_say_and_how_long_it_took(window):
    window.new_example("Portal frame (2D)")
    window.view.viewport.picked.emit(("member", 2))
    window.run_analysis()  # the tests' runner solves at once
    panel = window.properties_panel
    assert "kN" in panel.details.text() and panel.details.text()[0].isupper()
    assert window.solved_item.isVisible() and window.solved_item.text().startswith("Solved in ")
    edit(window)  # which drops the results
    assert not window.solved_item.isVisible() and panel.details.text() == ""
    assert panel.picked == ("member", 2)  # still picked, as the view still marks it


def test_a_pick_of_what_is_no_longer_there_shows_nothing(window):
    window.new_example("Portal frame (2D)")
    window.view.viewport.picked.emit(("member", 99))
    assert window.properties_panel.picked is None and not window.selected.isVisible()


def test_how_long_an_analysis_took_is_said_to_a_tenth_of_a_second_under_ten():
    assert [seconds(s) for s in (0.04, 0.42, 4.25, 9.94, 9.96, 42.4)] == [
        "0.0 s", "0.4 s", "4.2 s", "9.9 s", "10 s", "42 s"]


def test_examples_are_counted_too(window):
    for name in templates.EXAMPLES:
        window.new_example(name)
        assert window.model_panel.counts() == part_counts(window.session.project)
