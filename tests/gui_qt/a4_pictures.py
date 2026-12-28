"""Draw A4's pictures, in all four looks, with the window offscreen, each above its mockup as
Edge draws it: the Assistant's conversation asking to delete a member, the way in with the API
key dialog over the window, the budget card, and Settings ▸ Assistant.

Usage: QT_QPA_PLATFORM=offscreen FLEXUS_VIEWPORT=image python a4_pictures.py OUTDIR MOCKDIR
(MOCKDIR holds <Screen>-<look>.png for Assistant, AssistantStart, AssistantBudget and
AssistantSettings, drawn from docs/design/mockups, at 1x or 2x; never run by the tests; the
pictures stay out of git). Writes OUTDIR/<look>-assistant.png, -assistantstart.png,
-assistantbudget.png and -assistantsettings.png. No account is read and nothing is sent: the
credential store is an empty one of the script's own, and the conversation is made up here.
"""
# ruff: noqa: E402
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Never the user's account, settings or logs.
OWN = Path(tempfile.mkdtemp(prefix="a4-pictures-"))
os.environ.update(ANTHROPIC_CONFIG_DIR=str(OWN / "anthropic"), FLEXUS_LOG_DIR=str(OWN / "logs"),
                  FLEXUS_SETTINGS=str(OWN / "settings.ini"))
for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
    os.environ.pop(name, None)

from PIL import Image
from PySide6.QtCore import QPoint

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from assistant_fakes import KEY, FakeKeyring
from u11_pictures import LOOKS, grab, make, pixels, reference, settle, stack

from flexus.app.assistant import account, asking, chat, conversation, steps
from flexus.gui.qt import boot
from flexus.gui.qt.assistantask import KeyDialog
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.look import Look
from flexus.gui.qt.settings import SettingsDialog

KEYRING = FakeKeyring()
account._keyring = lambda: KEYRING
STORED = ("Flexus", "Anthropic API key")


def fill(window):
    """The mockup's conversation."""
    engine, step = window.assistant.engine, steps.Step
    engine.items[:] = [
        chat.You("Build the footbridge from these drawings, add the crowd load and find its "
                 "ultimate load.", ["C:/w/elevation.dxf", "C:/w/sections.xlsx"]),
        chat.Claude("1", "I'll build the truss from the elevation, take the sections from the "
                         "schedule, then run the nonlinear study.", True),
        chat.StepList([step("read", "Read elevation.dxf and sections.xlsx"),
                       step("edit", "Added 50 nodes and 131 members", before=0, after=1),
                       step("edit", "Set 3 sections, S355", before=1, after=2),
                       step("edit", "Added load case Crowd 5 kN/m²", before=2, after=3),
                       step("run", "Ran Ultimate load", "you allowed · 4.2 s")]),
        chat.Claude("2", "At λ\u00a0=\u00a00.90 the highest utilisation is 0.86, in bottom "
                         "chord B7 at midspan; B7 first yields at about λ\u00a0=\u00a00.97. One "
                         "thing to tidy: member B21 is only 0.12\u00a0m long.", True)]
    engine.undo_state = lambda found: "undo" if found.kind == "edit" else ""


def save(shot, mocks, screen, name, out):
    path = out / f"{name}-{screen.lower()}.png"
    stack(shot, reference(mocks, screen, name, shot.width)).save(path)


def main():
    out, mocks = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    app = boot.application()
    for name in LOOKS:
        KEYRING.stored.clear()
        window = make(name)
        window.show_assistant()
        settle()
        shot = grab(window)
        dialog = KeyDialog(window.assistant, window)
        restyle_all(dialog, Look(name))
        dialog.show()
        dialog.field.setText("abcdefghijkl")
        settle()
        at = dialog.pos() - window.mapToGlobal(QPoint(0, 0))
        shot.paste(Image.fromarray(pixels(dialog.grab().toImage())), (at.x(), at.y()))
        save(shot, mocks, "AssistantStart", name, out)
        dialog.reject()

        KEYRING.stored[STORED] = KEY
        window.assistant.refresh()
        fill(window)
        engine = window.assistant.engine
        engine.items.append(chat.Card(conversation.ToolCall("c", "delete_rows", {}),
                                      asking.Question(
            "Delete member B21?", "Claude wants to delete B21 and join nodes N21 and N22. You "
                                  "can undo it.", "Delete")))
        engine.state, engine.spent = "asking", 42
        window.assistant.changed.emit()
        settle()
        save(grab(window), mocks, "Assistant", name, out)

        engine.items[-1] = chat.BudgetCard(201, 200)
        engine.state, engine.spent = "budget", 201
        window.assistant.changed.emit()
        settle()
        save(grab(window), mocks, "AssistantBudget", name, out)

        KEYRING.stored.clear()  # signed in with the Console, as the board shows
        for part in ("configs", "credentials"):
            (OWN / "anthropic" / part).mkdir(parents=True, exist_ok=True)
            (OWN / "anthropic" / part / "default.json").write_text("{}")
        window.assistant.refresh()
        window.assistant.begin()
        settings = SettingsDialog(window.appearance, window, window.units_choice, "Assistant",
                                  window.agent_link, window.assistant)
        restyle_all(settings, Look(name))
        settings.show()
        settle()
        save(grab(settings), mocks, "AssistantSettings", name, out)
        settings.reject()
        for part in ("configs", "credentials"):
            (OWN / "anthropic" / part / "default.json").unlink()
        engine.state = "idle"
        window.session.load(window.session.project)
        window.close()
    app.processEvents()


if __name__ == "__main__":
    main()
