"""Edits through the project session (ProjectSession.edit): each is made on a copy of the
project, which replaces it only once the edit is complete. So an edit is all or nothing,
and a project it replaced, which undo will keep, never changes."""

from dataclasses import asdict, dataclass, field, fields, is_dataclass

import pytest

from flexus.app import templates
from flexus.app.session import Event, ProjectSession, copy_project
from flexus.core.model.project import MemberLoad, NodeLoad, Project, ProjectError, SectionDef


def state(session):
    return (session.project, session.path, session.revision, session.dirty, session.results)


def test_an_edit_replaces_the_project_with_an_edited_copy():
    session = ProjectSession(templates.cantilever())
    session.set_results("results")
    heard = []
    session.subscribe(heard.append)
    before, revision = session.project, session.revision
    added = session.edit("Add node 9", lambda project: project.add_node(9, (0, 0, 9)))
    assert added == 9  # what the change returned
    assert 9 in session.project.nodes and 9 not in before.nodes
    assert session.dirty and session.revision != revision and session.results is None
    assert heard == [Event("edited", dropped_results=True, label="Add node 9")]


def test_an_edit_without_results_to_drop_says_so():
    session = ProjectSession(templates.cantilever())
    heard = []
    session.subscribe(heard.append)
    session.edit("Change the analysis settings",
                 lambda project: setattr(project.settings, "modes", 3))
    assert heard == [Event("edited", label="Change the analysis settings")]
    session.mark_changed()  # an edit made in place has no label
    assert heard[-1] == Event("edited")


@pytest.mark.parametrize("error", [ProjectError("Node 9 already exists."), KeyboardInterrupt()],
                         ids=["refused", "interrupted"])
def test_an_edit_is_all_or_nothing(error):
    """Several of the project's methods, then one that fails, or Ctrl+C part-way: the
    project is as it was, and no one hears of an edit."""
    session = ProjectSession(templates.portal_frame())
    session.set_results("results")
    before, kept = state(session), asdict(session.project)
    heard = []
    session.subscribe(heard.append)

    def change(project):
        project.add_node(9, (9.0, 0.0, 0.0))
        project.update_node(2, 20, project.nodes[2])  # renames it in its members, in place
        project.settings.modes = 3
        raise error

    with pytest.raises(type(error)):
        session.edit("Paste nodes", change)
    assert state(session) == before and asdict(session.project) == kept and heard == []


def test_no_edit_changes_a_project_it_replaced():
    """Every kind of edit, those that change the project's own objects in place among them:
    renaming a node, a section or a material changes the members that use them."""
    session = ProjectSession(templates.portal_frame())

    def section_params(project):
        project.sections["IPE 300"].params["h"] = 0.31  # an object of the copy, in place

    edits = {
        "rename a node": lambda p: p.update_node(2, 20, p.nodes[2]),
        "rename a section": lambda p: p.update_section("HEB 200", "HEB 220",
                                                       SectionDef("rectangle", {"b": 0.22,
                                                                                "h": 0.22})),
        "rename a material": lambda p: p.update_material("Steel", "S355", p.materials["Steel"]),
        "change the settings": lambda p: setattr(p.settings, "planar", False),
        "change a section in place": section_params,
        "change a support": lambda p: p.update_support(1, 1, ("ux", "uy", "uz")),
        "change a point load": lambda p: p.update_node_load(20, 20, NodeLoad(fz=-5e3)),
        "change a member load": lambda p: p.update_member_load(2, 2, MemberLoad(wz=-3e3)),
        "roll a member": lambda p: setattr(p.members[3], "roll", 90.0),
        "add nodes": lambda p: p.add_nodes([(30, (1.0, 0.0, 0.0)), (31, (2.0, 0.0, 0.0))]),
        "delete a node and its member": lambda p: p.delete_node(4),
    }
    replaced = []
    for label, change in edits.items():
        replaced.append((label, session.project, asdict(session.project)))
        session.edit(label, change)
    for label, project, kept in replaced:
        assert asdict(project) == kept, f"the edit after the project was replaced: {label}"
    edited = session.project
    assert edited.members[1].start == 1 and edited.members[1].end == 20
    assert edited.members[1].section == "HEB 220" and edited.members[1].material == "S355"
    assert 4 not in edited.nodes and 3 not in edited.members


def parts(value, path="project"):
    """The (path, object) of each part of ``value`` that could change in place: each dict,
    and each object of a dataclass. Strings, numbers, None, tuples of them and frozen
    dataclasses (a project's units) can't."""
    if isinstance(value, (str, int, float, type(None))):
        return []
    if is_dataclass(value) and value.__dataclass_params__.frozen:
        return []
    if isinstance(value, tuple):
        return [part for i, item in enumerate(value) for part in parts(item, f"{path}[{i}]")]
    if isinstance(value, dict):
        return [(path, value)] + [part for key, item in value.items()
                                  for part in parts(item, f"{path}[{key!r}]")]
    assert is_dataclass(value), f"{path} is a {type(value).__name__}, which this test can't read"
    return [(path, value)] + [part for f in fields(value)
                              for part in parts(getattr(value, f.name), f"{path}.{f.name}")]


def shared(project, copy):
    """The paths of the parts of ``project`` that could change in place and that ``copy``
    shares."""
    original, copied = parts(project), parts(copy)
    assert [path for path, _ in original] == [path for path, _ in copied]
    return [path for (path, a), (_, b) in zip(original, copied, strict=True) if a is b]


@pytest.mark.parametrize("name", list(templates.EXAMPLES))
def test_a_copy_equals_its_project_and_shares_nothing_that_could_change(name):
    """Whatever is added to a project later: copy_project shares a field it doesn't name,
    and parts finds it, even empty (the next test)."""
    project = templates.EXAMPLES[name]()
    copy = copy_project(project)
    assert asdict(copy) == asdict(project)
    assert shared(project, copy) == []


def test_a_field_added_to_projects_later_is_kept_by_edits_and_found_shared():
    """As Phase 1's springs might be, before copy_project is taught to copy them: an edit
    keeps them, and the test above fails, though no example has any springs."""

    @dataclass
    class WithSprings(Project):
        springs: dict = field(default_factory=dict)

    example = templates.cantilever()
    project = WithSprings(**{f.name: getattr(example, f.name) for f in fields(Project)})
    assert shared(project, copy_project(project)) == ["project.springs"]
    session = ProjectSession(project)
    project.springs[2] = 1e6
    session.edit("Change the analysis settings", lambda p: setattr(p.settings, "modes", 3))
    assert session.project.springs == {2: 1e6} and session.project.settings.modes == 3
