"""The flexus command: run, check and gui, what they print, and their exit statuses."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import flexus
from flexus import __main__ as entry
from flexus import cli
from flexus.app import reports, templates
from flexus.core.model.project import MaterialDef
from flexus.io import native_json

V1 = Path(__file__).parent / "data" / "projects" / "v1"
FRAME = V1 / "portal_frame.json"


def run(*argv, gui=None):
    return cli.main([str(a) for a in argv], gui=gui)


def summary(path, **analyses):
    project = native_json.load(path)
    return reports.summary(reports.analyze(project, **analyses), project)


def test_run_prints_the_summary(capsys):
    assert run("run", FRAME) == 0
    out, err = capsys.readouterr()
    assert out.splitlines() == summary(FRAME) and err == ""


@pytest.mark.parametrize("asked, analyses", [
    (["static"], {"modal": False, "buckling": False}),
    (["modal,buckling"], {"static": False}),
    (["static", "modal"], {"buckling": False}),
    ([" buckling "], {"static": False, "modal": False}),
])
def test_run_solves_the_analyses_asked_for(capsys, asked, analyses):
    assert run("run", FRAME, *[a for kinds in asked for a in ("--analysis", kinds)]) == 0
    assert capsys.readouterr().out.splitlines() == summary(FRAME, **analyses)


def test_run_writes_the_csv_file(tmp_path, capsys):
    out = tmp_path / "frame results.csv"
    assert run("run", FRAME, "--csv", out) == 0
    project = native_json.load(FRAME)
    reports.write_csv(reports.analyze(project), project, tmp_path / "expected.csv")
    assert out.read_bytes() == (tmp_path / "expected.csv").read_bytes()


def test_strict_stops_when_an_analysis_asked_for_does_not_apply(tmp_path, capsys):
    project = templates.cantilever()
    for name in project.materials:
        project.materials[name] = MaterialDef(E=200e9, nu=0.3, rho=0.0)  # no mass, no modes
    path = tmp_path / "massless.json"
    native_json.save(project, path)
    assert run("run", path) == 0
    assert "Natural frequencies skipped" in capsys.readouterr().out
    assert run("run", path, "--strict") == 2
    assert capsys.readouterr().err.startswith("flexus: Natural frequencies need a density")


def test_check_says_what_it_checked_and_notes(tmp_path, capsys):
    assert run("check", FRAME) == 0
    project = native_json.load(FRAME)
    count = len(project.members) * project.settings.elements_per_member
    assert capsys.readouterr().out.splitlines() == [
        f"{project.title}: {len(project.nodes)} nodes, {len(project.members)} members, "
        f"{count} beam elements. No problems found."]
    project.add_node(99, (50.0, 50.0, 50.0))  # a node no member reaches is left out
    path = tmp_path / "loose.json"
    native_json.save(project, path)
    assert run("check", path) == 0
    assert capsys.readouterr().out.splitlines()[1] == ("Left out node 99, which is not "
                                                       "connected to any member.")


def test_problems_with_what_was_asked_give_status_2(tmp_path, capsys):
    unsupported = templates.cantilever()
    unsupported.supports.clear()
    native_json.save(unsupported, tmp_path / "unsupported.json")
    (tmp_path / "notes.txt").write_text("not a project", encoding="utf-8")
    frame = tmp_path / "frame.json"
    frame.write_bytes(FRAME.read_bytes())
    cases = [
        ([], "the following arguments are required"),
        (["run"], "the following arguments are required"),
        (["fly", FRAME], "invalid choice"),
        (["run", FRAME, "--analysis", "transient"], "choose from static, modal, buckling"),
        (["run", FRAME, "--anal", "static"], "unrecognized arguments"),  # no abbreviations
        (["run", tmp_path / "missing.json"], "flexus: couldn't read"),
        (["run", tmp_path], "flexus: couldn't read"),
        (["check", tmp_path / "notes.txt"], "flexus: This file isn't a Flexus project."),
        (["check", tmp_path / "unsupported.json"], "flexus: Add a support"),
        (["run", frame, "--csv", frame], "would overwrite the project file"),
        (["run", frame, "--csv", "-"], "doesn't write to standard output"),
        (["run", frame, "--csv", tmp_path], "flexus: couldn't write"),
    ]
    for argv, message in cases:
        assert run(*argv) == 2, argv
        assert message in capsys.readouterr().err, argv
    assert frame.read_bytes() == FRAME.read_bytes()  # the project was left as it was


def test_version(capsys):
    assert run("--version") == 0
    assert capsys.readouterr().out == f"flexus {flexus.__version__}\n"


def test_something_going_wrong_inside_gives_status_1(monkeypatch, capsys):
    def broken(*args, **kwargs):
        raise RuntimeError("a bug")

    monkeypatch.setattr(reports, "analyze", broken)
    assert run("run", FRAME) == 1
    err = capsys.readouterr().err
    assert "RuntimeError: a bug" in err and "Please report it" in err


def test_ctrl_c_gives_status_130(monkeypatch, capsys):
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(reports, "analyze", interrupted)
    assert run("run", FRAME) == 130
    assert capsys.readouterr().err == "flexus: stopped\n"


def test_gui_starts_the_app_it_is_given(capsys):
    calls = []

    def start(argv):
        calls.append(argv)
        return 7

    assert run("gui", FRAME, gui=start) == 7
    assert run("gui", gui=start) == 7
    assert calls == [[str(FRAME)], []]
    assert run("gui") == 2  # cli.main called without a way to start the app
    assert "flexus-gui" in capsys.readouterr().err


def test_gui_without_matplotlib_says_what_to_install(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "matplotlib", None)

    def opened(argv):
        raise AssertionError("no window without matplotlib")

    monkeypatch.setattr("flexus.gui.main", opened)
    assert entry.main(["gui"]) == 1
    err = capsys.readouterr().err
    assert "needs matplotlib" in err and "pip install matplotlib" in err


def test_output_to_a_file_or_pipe_is_utf8():
    # The summary has minus signs, which Python before 3.15 writes to a pipe in the Windows
    # code page, and can't.
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env["PYTHONUTF8"] = "0"
    out = subprocess.run([sys.executable, "-m", "flexus", "run", str(FRAME)],
                         capture_output=True, env=env, check=True)
    assert out.stdout.decode("utf-8").splitlines() == summary(FRAME)
    assert any("−" in line for line in summary(FRAME))
