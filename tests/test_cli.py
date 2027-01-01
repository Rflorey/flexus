"""The flexus command: run, check, gui and mcp, what they print, and their exit statuses."""

import os
import re
import stat
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

import flexus
from flexus import __main__ as entry
from flexus import cli
from flexus.app import checks, checktext, reports, templates
from flexus.core import units
from flexus.core.model.design import Design
from flexus.core.model.project import MaterialDef
from flexus.gui import qt as qt_app
from flexus.io import native_json

V1 = Path(__file__).parent / "data" / "projects" / "v1"
FRAME = V1 / "portal_frame.json"


def run(*argv, gui=None):
    return cli.main([str(a) for a in argv], gui=gui)


def run_mcp(*argv, mcp):
    return cli.main([str(a) for a in argv], mcp=mcp)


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
    first, note = capsys.readouterr().out.splitlines()
    assert first.startswith(f"{project.title}: {len(project.nodes) - 1} nodes,")  # as run says
    assert note == "Left out node 99, which is not connected to any member."


@pytest.fixture(scope="module")
def bridge(tmp_path_factory):
    path = tmp_path_factory.mktemp("bridge") / "bridge.json"
    native_json.save(templates.EXAMPLES["Footbridge 36 m"](), path)
    return path


def test_design_prints_the_checks_and_the_numbers_of_the_members_asked_for(bridge, capsys):
    project = native_json.load(bridge)
    checked = checks.check(project)
    assert run("design", bridge) == 0
    out, err = capsys.readouterr()
    assert out.splitlines() == checktext.summary(checked, project) and err == ""
    assert run("design", bridge, "--member", "71,25", "--member", "1, 71") == 0
    lines = capsys.readouterr().out.splitlines()[len(out.splitlines()):]
    assert lines == ["", *checktext.calculation(checked, project, 71),
                     "", checktext.left_out_text(project, 25, checked.left_out[25]),
                     "", *checktext.calculation(checked, project, 1)]


@pytest.mark.parametrize("page, example, member", [
    ("design-checks.md", "Footbridge 36 m", 71), ("design-checks-aisc.md", "Office frame", 16)])
def test_the_pages_on_the_checks_show_what_design_prints(page, example, member, tmp_path, capsys):
    text = (Path(__file__).parents[1] / "docs" / page).read_text(encoding="utf-8")
    shown = re.findall(r"```text\n(.*?)```", text, flags=re.S)
    native_json.save(templates.EXAMPLES[example](), tmp_path / "example.json")
    assert run("design", tmp_path / "example.json", "--member", member) == 0
    printed = capsys.readouterr().out
    assert len(shown) == 2 and all(part in printed for part in shown)


def test_design_writes_every_member_to_the_csv_file(bridge, tmp_path, capsys):
    out = tmp_path / "checks.csv"
    assert run("design", bridge, "--csv", out) == 0
    project = native_json.load(bridge)
    checked = checks.check(project)
    reports.write_report(tmp_path / "expected.csv", "member checks", project,
                         checktext.summary(checked, project), [checktext.table(checked, project)])
    assert out.read_bytes() == (tmp_path / "expected.csv").read_bytes()
    text = out.read_text(encoding="utf-8-sig").splitlines()
    assert text[0] == f"Flexus {flexus.__version__} member checks,Footbridge 36 m"
    assert len(text[text.index("Member checks") + 2:]) == len(project.members)


def test_design_goes_by_the_code_it_is_given(tmp_path, capsys):
    """And a member that fails is a result, not a problem with what was asked."""
    project = native_json.load(FRAME)
    for name, material in project.materials.items():
        project.materials[name] = MaterialDef(material.E, material.nu, grade="S235")
    for section in project.sections:
        project.update_section(section, section, replace(
            project.sections[section], shape="pipe", params=dict(d=0.05, t=0.004)))
    path = tmp_path / "thin.json"
    native_json.save(project, path)
    assert run("design", path) == 2
    assert capsys.readouterr().err == ("flexus: the project has no design code: give one, such as "
                                       "--code en-1993\n")
    assert run("design", path, "--code", "en-1993") == 0
    assert " fail" in capsys.readouterr().out
    assert not native_json.load(path).design.code  # the file was left as it was
    project.set_design(Design("aisc-asd"))
    native_json.save(project, path)
    assert run("design", path) == 0
    assert " checked to AISC 360-22, ASD." in capsys.readouterr().out.splitlines()[0]
    assert run("design", path, "--code", "en-1993") == 0
    assert " checked to EN 1993-1-1:2005." in capsys.readouterr().out.splitlines()[0]


def test_values_are_in_the_units_of_the_project(tmp_path, capsys):
    """In kips and feet for a project that is shown in them, whatever was in use before."""
    project = templates.EXAMPLES["Office frame"]()
    path, table, results = (tmp_path / name for name in ("office.json", "a.csv", "b.csv"))
    native_json.save(project, path)
    before = units.current()
    assert project.units != before
    assert run("design", path, "--member", "16", "--csv", table) == 0
    lines = capsys.readouterr().out.splitlines()
    assert run("run", path, "--analysis", "static", "--csv", results) == 0
    ran = capsys.readouterr().out.splitlines()
    assert units.current() == before
    checked = checks.check(project)
    units.use(project.units)
    assert lines == [*checktext.summary(checked, project), "",
                     *checktext.calculation(checked, project, 16)]
    assert any(line.endswith(" kip·ft") for line in lines)
    assert ran == reports.summary(reports.analyze(project, modal=False, buckling=False), project)
    assert "Along it (ft)" in table.read_text(encoding="utf-8-sig")
    assert " (kip)" in results.read_text(encoding="utf-8-sig")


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
        (["run", frame, "--csv", tmp_path], "is a folder"),
        (["run", frame, "--csv", ""], "--csv needs a file name"),
        (["run", frame, "--csv", tmp_path / "missing" / "out.csv"], "a folder that doesn't exist"),
        (["run", tmp_path / "missing.json", "--csv", tmp_path / "missing.json"], "couldn't read"),
        (["run", ""], "give the project file"),
        (["design"], "the following arguments are required"),
        (["design", tmp_path / "missing.json"], "couldn't read"),
        (["design", frame, "--code", "en-1992"], "invalid choice"),
        (["design", frame, "--csv", frame], "would overwrite the project file"),
        (["design", frame, "--code", "en-1993", "--member", "99"], "--member 99: there is no such"),
        (["design", frame, "--member", "three"], "give the numbers of members, separated by"),
        (["design", frame, "--member", ","], "give the numbers of members, separated by"),
        (["design", frame, "--code", "en-1993"], "No member is ready to check"),
    ]
    for argv, message in cases:
        assert run(*argv) == 2, argv
        err = capsys.readouterr().err
        assert message in err and "Traceback" not in err, argv
    assert frame.read_bytes() == FRAME.read_bytes()  # the project was left as it was


def test_odd_titles_and_paths_are_reported_not_crashed_on(tmp_path, monkeypatch, capsys):
    project = native_json.load(FRAME)
    project.title = "Red\x1b[31m alert\x07"  # a terminal would act on these
    path = tmp_path / "odd.json"
    native_json.save(project, path)
    assert run("run", path) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith("Red\\x1b[31m alert\\x07")

    project.title = "half a pair \ud800"  # can't be written as UTF-8
    native_json.save(project, path)
    assert run("run", path, "--csv", tmp_path / "out.csv") == 2
    err = capsys.readouterr().err
    assert "text that can't be written" in err and "Traceback" not in err

    def loop(self, *args, **kwargs):
        raise OSError(62, "Too many levels of symbolic links")

    monkeypatch.setattr(Path, "resolve", loop)
    assert run("run", FRAME, "--csv", tmp_path / "out.csv") == 2
    assert "can't be used" in capsys.readouterr().err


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


def test_problems_with_the_csv_file_are_found_before_solving(tmp_path, monkeypatch, capsys):
    frame = tmp_path / "frame.json"
    frame.write_bytes(FRAME.read_bytes())

    def solve(*args, **kwargs):
        raise AssertionError("refused after solving")

    monkeypatch.setattr(reports, "analyze", solve)
    monkeypatch.chdir(tmp_path)
    for out in ("frame.json", str(frame), "", tmp_path, tmp_path / "missing" / "out.csv"):
        assert run("run", frame, "--csv", out) == 2, out  # also the project's own name
    assert "refused after solving" not in capsys.readouterr().err


def test_output_whose_reader_stops_is_dropped_and_the_csv_still_written(tmp_path, monkeypatch):
    class Gone:
        def write(self, text):
            raise BrokenPipeError

        def flush(self):
            raise BrokenPipeError

    out = tmp_path / "results.csv"
    monkeypatch.setattr(sys, "stdout", Gone())
    assert run("run", FRAME, "--csv", out) == 0 and out.exists()
    monkeypatch.setattr(sys, "stdout", None)  # pythonw, or output closed with >&-
    out.unlink()
    assert run("run", FRAME, "--csv", out) == 0 and out.exists()


def test_gui_starts_the_app_it_is_given(capsys):
    calls = []

    def start(argv):
        calls.append(argv)
        return 7

    assert run("gui", FRAME, gui=start) == 7
    assert run("gui", gui=start) == 7
    assert run("gui", "--qt", FRAME, gui=start) == 7 and run("gui", "--tk", gui=start) == 7
    assert calls == [[str(FRAME)], [], ["--qt", str(FRAME)], ["--tk"]]
    assert run("gui") == 2  # cli.main called without a way to start the app
    assert "flexus-gui" in capsys.readouterr().err
    assert run("gui", "--qt", "--tk", gui=start) == 2 and len(calls) == 4
    assert "not allowed with argument --qt" in capsys.readouterr().err


def test_mcp_serves_the_project_it_is_given(tmp_path, monkeypatch, capsys):
    served = []
    load = lambda: served.append  # noqa: E731
    assert run_mcp("mcp", mcp=load) == 0
    assert served[-1].session.path is None and served[-1].workdir == Path.cwd()
    monkeypatch.chdir(V1)
    assert run_mcp("mcp", FRAME.name, mcp=load) == 0
    assert served[-1].session.project.members and served[-1].workdir == V1.absolute()
    assert run_mcp("mcp", FRAME, "--workdir", tmp_path, mcp=load) == 0
    assert served[-1].workdir == tmp_path
    assert capsys.readouterr() == ("", "")  # standard output is the protocol's

    for argv, message in [
            (["mcp", tmp_path / "missing.json"], "flexus: couldn't read"),
            (["mcp", ""], "give the project file"),
            (["mcp", "--workdir", tmp_path / "missing"], "isn't a folder"),
            (["mcp", "--workdir", ""], "isn't a folder")]:
        assert run_mcp(*argv, mcp=load) == 2, argv
        assert message in capsys.readouterr().err, argv
    assert run("mcp") == 2  # cli.main called without a way to load the server
    assert "python -m flexus mcp" in capsys.readouterr().err
    assert len(served) == 3


def test_mcp_without_the_sdk_says_what_to_install(monkeypatch, capsys):
    for name in [m for m in sys.modules if m.split(".")[0] in ("mcp", "mcp_types")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "flexus.mcp.server", raising=False)
    monkeypatch.setitem(sys.modules, "mcp", None)  # import mcp now fails, installed or not
    assert entry.main(["mcp"]) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert err == ('flexus mcp needs the MCP SDK: uv sync --extra mcp, or pip install -e '
                   '".[mcp]"\n')


def test_the_other_commands_load_no_mcp_sdk():
    code = ("import sys\n"
            "from flexus import __main__\n"
            f"assert __main__.main(['check', {str(FRAME)!r}]) == 0\n"
            "assert not {'mcp', 'flexus.mcp', 'anyio'} & set(sys.modules)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env=plain_env())
    assert done.returncode == 0, done.stderr


def test_flexus_gui_hands_the_command_line_to_the_app(monkeypatch, capsys):
    """flexus.gui.main chooses the app and checks what it needs, so the command checks
    nothing itself. What stops the app from starting is said on stderr."""
    calls = []

    def start(argv, *, explain):
        calls.append(argv)
        explain(f"a problem with {argv}")
        return 7

    monkeypatch.setattr("flexus.gui.main", start)
    assert entry.main(["gui", str(FRAME)]) == 7 and entry.main(["gui"]) == 7
    assert entry.main(["gui", "--qt", str(FRAME)]) == 7
    assert calls == [[str(FRAME)], [], ["--qt", str(FRAME)]]
    assert "a problem with ['--qt'," in capsys.readouterr().err


def test_gui_without_matplotlib_says_what_to_install(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "matplotlib", None)
    # Without Tk too, so that a window can't open even if the check were missed: the
    # message would then be Tk's. Nor may the new app's, where it is installed.
    monkeypatch.setitem(sys.modules, "tkinter", None)
    monkeypatch.setattr(qt_app, "load", lambda: pytest.fail("it tried to load the new app"))
    assert entry.main(["gui", "--tk"]) == 1  # the classic app is asked for, not the default
    err = capsys.readouterr().err
    assert "needs matplotlib" in err and "uv sync --extra gui" in err


def test_gui_with_a_matplotlib_that_wont_load_says_so(broken_matplotlib, monkeypatch, capsys):
    """Not that it needs installing, as it is installed."""
    monkeypatch.setitem(sys.modules, "tkinter", None)  # as above
    monkeypatch.setattr(qt_app, "load", lambda: pytest.fail("it tried to load the new app"))
    assert entry.main(["gui", "--tk"]) == 1
    err = capsys.readouterr().err
    assert ("The Flexus desktop app couldn't load matplotlib: DLL load failed while importing "
            "_c_internal_utils") in err
    assert "needs matplotlib" not in err


def test_gui_qt_without_qt_says_what_to_install(monkeypatch, capsys):
    """And opens no window: not the classic app's in its place either."""
    monkeypatch.setattr(qt_app, "find_spec", lambda name: None)  # none of its packages
    monkeypatch.setattr(qt_app, "load", lambda: pytest.fail("it tried to load the app"))
    monkeypatch.setattr("flexus.gui._start_tk", lambda *args: pytest.fail("Tk started"))
    assert entry.main(["gui", "--qt", str(FRAME)]) == 1
    err = capsys.readouterr().err
    assert "needs PySide6" in err and "uv sync --extra gui\n" in err
    assert "FLEXUS_GUI" not in err and "opens by default" not in err  # --qt asked for it


def test_gui_says_when_the_default_opens_the_new_app(monkeypatch, capsys):
    """And still opens no window, nor the classic app in its place."""
    monkeypatch.delenv("FLEXUS_GUI", raising=False)
    monkeypatch.setattr(qt_app, "find_spec", lambda name: None)
    monkeypatch.setattr(qt_app, "load", lambda: pytest.fail("it tried to load the app"))
    monkeypatch.setattr("flexus.gui._start_tk", lambda *args: pytest.fail("Tk started"))
    assert entry.main(["gui"]) == 1
    err = capsys.readouterr().err
    assert "needs PySide6" in err
    assert err.rstrip().endswith("The new app opens by default: --tk opens the classic one, "
                                 "for this release.")


def test_gui_says_when_flexus_gui_asked_for_the_new_app(monkeypatch, capsys):
    """FLEXUS_GUI may have been set long before, and the extra since removed by a uv sync
    without it: the message names the variable, and how to open the classic app."""
    monkeypatch.setenv("FLEXUS_GUI", "qt")
    monkeypatch.setattr(qt_app, "find_spec", lambda name: None)
    monkeypatch.setattr(qt_app, "load", lambda: pytest.fail("it tried to load the app"))
    monkeypatch.setattr("flexus.gui._start_tk", lambda *args: pytest.fail("Tk started"))
    assert entry.main(["gui"]) == 1
    err = capsys.readouterr().err
    assert "needs PySide6" in err
    assert err.rstrip().endswith("The FLEXUS_GUI environment variable asked for the new app: "
                                 "--tk opens the classic one.")


def plain_env():
    """The environment without the settings that would make Python write UTF-8 anyway."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env["PYTHONUTF8"] = "0"
    return env


def test_output_to_a_file_or_pipe_is_utf8():
    # The summary has minus signs, which Python before 3.15 writes to a pipe in the Windows
    # code page, and can't.
    out = subprocess.run([sys.executable, "-m", "flexus", "run", str(FRAME)],
                         capture_output=True, env=plain_env(), check=True)
    assert out.stdout.decode("utf-8").splitlines() == summary(FRAME)
    assert any("−" in line for line in summary(FRAME))


def test_output_to_the_null_device_works(tmp_path):
    # Windows counts the null device as a console (isatty), in the Windows code page.
    out = tmp_path / "results.csv"
    done = subprocess.run([sys.executable, "-m", "flexus", "run", str(FRAME), "--csv", str(out)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=plain_env())
    assert done.returncode == 0 and done.stderr == b"" and out.exists()


def test_a_reader_that_stops_reading_is_no_error(tmp_path):
    out = tmp_path / "results.csv"
    child = subprocess.Popen([sys.executable, "-m", "flexus", "run", str(FRAME), "--csv", str(out)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=plain_env())
    child.stdout.close()  # gone before the child writes a line
    err = child.stderr.read()
    assert child.wait() == 0 and err == b"" and out.exists()


def test_python_m_flexus_gives_its_exit_status_and_usage():
    done = subprocess.run([sys.executable, "-m", "flexus", "run"], capture_output=True,
                          text=True, env=plain_env())
    assert done.returncode == 2 and done.stderr.startswith("usage: flexus run")


def test_a_csv_file_that_cant_be_written_is_reported_after_the_summary(tmp_path):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root can write to a read-only file")
    out = tmp_path / "locked.csv"
    out.write_text("in use", encoding="utf-8")
    out.chmod(stat.S_IREAD)  # read-only
    try:
        done = subprocess.run([sys.executable, "-m", "flexus", "run", str(FRAME), "--csv",
                               str(out)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              env=plain_env())
    finally:
        out.chmod(stat.S_IREAD | stat.S_IWRITE)
    lines = done.stdout.decode("utf-8").splitlines()
    assert done.returncode == 2 and lines[:-1] == summary(FRAME)
    assert lines[-1].startswith(f"flexus: couldn't write {out}")
