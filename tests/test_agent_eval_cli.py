"""flexus evals: list, run, grade and replay. run is on a fake of the API: no test calls the
network or reads the user's own sign-in."""

import builtins
import sys

import pytest
from agent_eval_references import REFERENCES, as_recording
from assistant_fakes import KEY, FakeKeyring, Server
from test_agent_eval_live import plan

from flexus import cli
from flexus.app.assistant.account import Account
from flexus.app.evals import TASKS, live, recording
from flexus.io import native_json


@pytest.fixture(autouse=True)
def private_state(tmp_path, monkeypatch):
    monkeypatch.setenv("FLEXUS_STATE_DIR", str(tmp_path / "state"))


def fake_account(tmp_path, monkeypatch, server, key=KEY):
    def account(settings):
        return Account(settings, keyring=FakeKeyring(key), client_factory=server.factory,
                       environ={"ANTHROPIC_CONFIG_DIR": str(tmp_path / "no-ant")})

    monkeypatch.setattr(live, "default_account", account)


def run(*argv):
    return cli.main(["evals", *(str(a) for a in argv)])


def reference(task_id, tmp_path):
    return as_recording(TASKS[task_id], REFERENCES[task_id]())


def test_list_names_every_task(capsys):
    assert run("list") == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == len(TASKS)
    assert all(line.startswith(f"{task.id}  {task.title}") for line, task
               in zip(lines, TASKS.values(), strict=True))


def test_grade_checks_a_saved_project(tmp_path, capsys):
    session, _ = recording.play(reference("simple-beam", tmp_path), tmp_path)
    path = tmp_path / "beam.json"
    native_json.save(session.project, path)
    assert run("grade", path, "--task", "simple-beam") == 0
    out = capsys.readouterr().out
    assert out.startswith("simple-beam: PASS: 9/9 checks")
    assert "not checked: a current static result" in out
    assert run("grade", path, "--task", "cantilever") == 1
    assert "failed: span" in capsys.readouterr().out
    assert run("grade", path, "--task", "nothing") == 2
    assert "There is no task called 'nothing'" in capsys.readouterr().err
    assert run("grade", tmp_path / "missing.json", "--task", "simple-beam") == 2
    assert run("grade", path) == 2


def test_replay_prints_the_grade_and_the_differences(tmp_path, capsys):
    path = tmp_path / "run.json"
    made = reference("simple-beam", tmp_path)
    recording.write(path, made)
    assert run("replay", path, path) == 0
    assert capsys.readouterr().out.count("simple-beam: PASS: 10/10 checks") == 2
    made["calls"][0]["error"] = True
    recording.write(path, made)
    assert run("replay", path) == 1
    assert "differs: Call 1 (add_rows)" in capsys.readouterr().out
    made["task_version"] = 99
    recording.write(path, made)
    assert run("replay", path, tmp_path / "missing.json") == 2
    err = capsys.readouterr().err
    assert "out of date" in err and "couldn't read" in err and "Traceback" not in err


def test_run_without_a_sign_in_says_how_to_sign_in(tmp_path, monkeypatch, capsys):
    server = Server()
    fake_account(tmp_path, monkeypatch, server, key=None)
    assert run("run", "simple-beam", "--yes") == 2
    assert capsys.readouterr().err == (
        "flexus: Sign in in Flexus (Assistant tab), or run `ant auth login`, or set "
        "ANTHROPIC_API_KEY.\n")
    assert server.calls == []


@pytest.mark.parametrize("answer", ["n", "", EOFError])
def test_run_asks_first_and_sends_nothing_on_no(tmp_path, monkeypatch, capsys, answer):
    pytest.importorskip("ezdxf")  # all eight tasks write their files first
    pytest.importorskip("openpyxl")
    server = Server()
    fake_account(tmp_path, monkeypatch, server)
    asked = []

    def typed(question):
        asked.append(question)
        if answer is EOFError:
            raise EOFError
        return answer

    monkeypatch.setattr(builtins, "input", typed)
    assert run("run") == 2
    out, err = capsys.readouterr()
    assert ("This runs 8 tasks with Claude Opus 5.5 on your Claude Console account: up to "
            "$2.00 each, $16.00 in all. Each conversation is deleted from Anthropic when its "
            "task ends.") in out
    assert asked and "Nothing was sent" in err and server.calls == []
    assert not (tmp_path / "state" / "evals" / "runs").exists()


def test_run_runs_the_tasks_and_writes_their_recordings(tmp_path, monkeypatch, capsys):
    calls = REFERENCES["simple-beam"]()
    server = Server(plan(calls, REFERENCES["cantilever"]()))
    fake_account(tmp_path, monkeypatch, server)
    monkeypatch.setattr(builtins, "input", lambda question: "y")
    assert run("run", "simple-beam", "cantilever", "--budget", "1", "--out", tmp_path / "out",
               "--show-replies") == 0
    out = capsys.readouterr().out
    assert "up to $1.00 each, $2.00 in all" in out and "  add_rows\n" in out
    assert "Claude: The first vertical frequency" in out
    assert out.count("PASS: ") == 2 and "2 of 2 tasks passed. Total cost $0.84." in out
    assert not server.sessions and len(server.deleted) == 2
    for name in ("simple-beam", "cantilever"):
        made = recording.read(tmp_path / "out" / f"{name}.json")
        assert made["source"] == "live" and "secret words" not in str(made)
    # The folder holds a run now.
    assert run("run", "simple-beam", "--yes", "--out", tmp_path / "out") == 2
    assert "already holds a run" in capsys.readouterr().err


def test_a_failed_task_gives_status_1_and_a_refused_account_ends_the_run(tmp_path,
                                                                         monkeypatch, capsys):
    server = Server(plan([], []))
    fake_account(tmp_path, monkeypatch, server)
    assert run("run", "cantilever", "--yes") == 1
    out = capsys.readouterr().out
    assert "FAIL: " in out and "failed: supports" in out and "(nudged)" in out
    assert (tmp_path / "state" / "evals" / "runs").is_dir()

    from assistant_fakes import ApiError

    server = Server()
    server.fail["agents.create"] = [ApiError(401)]
    fake_account(tmp_path, monkeypatch, server)
    assert run("run", "simple-beam", "cantilever", "--yes", "--out", tmp_path / "refused") == 2
    out, err = capsys.readouterr()
    assert "0 of 2 tasks passed" in out and "API key" in err
    assert len(server.done("agents.create")) == 1


@pytest.mark.parametrize("argv", [["run", "--budget", "0.1"], ["run", "--minutes", "0"],
                                  ["run", "nothing"], ["replay"], []])
def test_wrong_arguments_give_status_2(argv, tmp_path, monkeypatch, capsys):
    fake_account(tmp_path, monkeypatch, Server())
    assert run(*argv) == 2
    assert "Traceback" not in capsys.readouterr().err


def test_run_refuses_a_folder_task_without_its_libraries_before_sending(tmp_path, monkeypatch,
                                                                        capsys):
    server = Server()
    fake_account(tmp_path, monkeypatch, server)
    monkeypatch.setitem(sys.modules, "ezdxf", None)
    assert run("run", "dxf-portal", "--yes") == 2
    assert "files extra" in capsys.readouterr().err and server.calls == []
