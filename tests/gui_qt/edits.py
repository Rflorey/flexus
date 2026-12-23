"""Editing the window's project in a test as the person would: through the study's settings
(Studies ▸ Settings), the one part of a project the window can edit so far, which the
window's FakeDialogs answers."""

from flexus.gui.qt import study


def edit(window, **changes):
    """Change the study's settings as the person would, by ``changes`` (by study.NAMES): one
    more mode if none are given. The question this asks isn't left in the window's
    dialogs.asked, which a test checks for the questions it is about."""
    values = study.values_of(window.session.project, window.current_study)
    changes = changes or {"elements_per_member": values["elements_per_member"] + 1}
    window.dialogs.answers.append(("study_settings", {**values, **changes}))
    asked = len(window.dialogs.asked)
    window.study_settings_action.trigger()
    del window.dialogs.asked[asked:]


def edit_model(window):
    """Change the model as the person would, if the window could edit one: the first node put
    where it is, an edit that makes every study's results out of date, and has the 3D view
    draw the model again."""
    def touch(project):
        node = next(iter(project.nodes))
        project.update_node(node, node, project.nodes[node])

    window.bridge.edit("Change the model", touch, "The model changed.")
