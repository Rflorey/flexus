"""Draw A2b's pictures, in all four looks, with the window offscreen, each above its mockup as
Edge draws it: Settings ▸ AI agents with an agent connected, the Allow an agent? dialog over the
window, and the status bar's agent menu open over it.

Usage: QT_QPA_PLATFORM=offscreen FLEXUS_VIEWPORT=image python a2b_pictures.py OUTDIR MOCKDIR
(MOCKDIR holds <Screen>-<look>.png for Agents, AgentAsk and AgentOn, drawn by
docs/design/tools/render_mockups.py, at 1x or 2x; never run by the tests; the pictures stay out
of git). Writes OUTDIR/<look>-agents.png, -agentask.png and -agenton.png. No agent link is
served: the window is only made to look as with an agent connected.
"""
# ruff: noqa: E402
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QPoint

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from flexus.gui.qt import boot
from flexus.gui.qt.agentask import AskDialog
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.look import Look
from flexus.gui.qt.settings import SettingsDialog
from u11_pictures import LOOKS, grab, make, pixels, reference, settle, stack


def over(window, widget):
    """The window's picture with ``widget``, a dialog or popup of its own, drawn where it is."""
    shot = grab(window)
    at = widget.pos() - window.mapToGlobal(QPoint(0, 0))
    shot.paste(Image.fromarray(pixels(widget.grab().toImage())), (at.x(), at.y()))
    return shot


def save(shot, mocks, screen, name, out):
    """``shot`` above the mockup's picture, at its width."""
    path = out / f"{name}-{screen.lower()}.png"
    stack(shot, reference(mocks, screen, name, shot.width)).save(path)


def main():
    out, mocks = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    app = boot.application()
    for name in LOOKS:
        window = make(name)
        link = window.agent_link
        link._caller = SimpleNamespace(drop=lambda: None)  # as connected
        link.client, link.since, link.changes = "Claude Code", "14:02", 12
        link.access.enabled = True
        link.access.begin()
        link.changed.emit()
        settle()

        dialog = SettingsDialog(window.appearance, window, window.units_choice, "AI agents", link)
        restyle_all(dialog, Look(name))
        dialog.show()
        settle()
        save(grab(dialog), mocks, "Agents", name, out)
        dialog.reject()

        asked = AskDialog("Claude Code", window.session.project.title, window)
        asked.show()
        asked.place_over(window)
        settle()
        save(over(window, asked), mocks, "AgentAsk", name, out)
        asked.reject()

        window.open_agent_menu()
        settle()
        save(over(window, window.agent_menu), mocks, "AgentOn", name, out)
        window.agent_menu.hide()
        link._caller = None
        window.session.load(window.session.project)
        window.close()
    app.processEvents()


if __name__ == "__main__":
    main()
