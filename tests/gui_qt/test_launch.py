"""The new desktop app started as people start it: through flexus.gui.main, which
flexus-gui, flexus gui and main.py share, in a child process, as the smoke
test in test_platform.py starts it directly. tests/test_gui_launch.py has the launcher's
choices, checked without Qt."""

import sys

import pytest

from .test_platform import run_smoke_test, skip_without_a_3d_view


@pytest.mark.parametrize("flags", [(), ("--qt",)], ids=["by default", "with --qt"])
def test_the_launcher_starts_the_new_app_with_no_dpi_call(tmp_path, monkeypatch, flags):
    """The new app opens by default, and with --qt. Qt makes the process per-monitor DPI
    aware by itself. The classic app's DPI call, made before Qt starts, would leave it
    system aware, blurred on a monitor with another scale, so the launcher makes it only
    for the classic app."""
    monkeypatch.delenv("FLEXUS_GUI", raising=False)  # the child inherits it
    out, facts = run_smoke_test(tmp_path, tmp_path / "smoke.png", ("-m", "flexus.gui", *flags))
    if sys.platform == "win32":
        assert facts["dpi_awareness"] == "per-monitor v2", facts
        assert facts["app_id"] == "flexus.desktop", facts
    skip_without_a_3d_view(out, facts)
    assert out.returncode == 0, out.stdout + out.stderr
    assert facts["view"] == "interactive" and not facts["errors"], facts
