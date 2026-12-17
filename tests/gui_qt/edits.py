"""Editing the window's project in a test as the person would: through the study's settings
(Studies ▸ Settings), the one part of a project the window can edit so far, which the
window's FakeDialogs answers."""

from flexus.gui.qt import study


def edit(window, **changes):
    """Change the study's settings as the person would, by ``changes`` (by study.NAMES): one
    more mode if none are given. The question this asks isn't left in the window's
    dialogs.asked, which a test checks for the questions it is about."""
    values = study.values_of(window.session.project.settings)
    window.dialogs.answers.append(("study_settings",
                                   {**values, **(changes or {"modes": values["modes"] + 1})}))
    asked = len(window.dialogs.asked)
    window.study_settings_action.trigger()
    del window.dialogs.asked[asked:]
