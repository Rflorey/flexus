"""Recording and replaying the agent's eval runs, and what a recording may never hold."""

import getpass
import json
from pathlib import Path

import pytest
from agent_eval_references import REFERENCES, as_recording

from flexus.app import templates
from flexus.app.agent import Toolbox
from flexus.app.evals import TASKS, grade, recording
from flexus.app.session import ProjectSession

ROOT = Path(__file__).parent / "data" / "agent_evals"
RECORDED = sorted((ROOT / "recorded").glob("*.json"))
NEEDS = {"dxf-portal": "ezdxf", "spreadsheet-frame": "openpyxl"}
# Made in parts, so that no scanner of the repository takes them for real ones.
SECRETS = {
    "a key or ID": ["sk-" + "ant-api03-FAKEfake0123456789", "agent_" + "011FakeAbc",
                    "sesn_" + "011FakeAbc", "toolu_" + "011FakeAbc", "msg_" + "011FakeAbc",
                    "org-" + "0f0f0f0f-0000"],
    "an email address": ["someone" + "@" + "example.org"],
}


def recorded(task_id, tmp_path):
    """The reference recording of the task, graded, as the live runner makes one."""
    if task_id in NEEDS:
        pytest.importorskip(NEEDS[task_id])
    task = TASKS[task_id]
    made = as_recording(task, REFERENCES[task_id]())
    session, _ = recording.play(made, tmp_path)
    found = grade(task, session, replies=["It is 11.44 Hz."], folder=tmp_path)
    return recording.make(task, model="claude-opus-5-5", source="live", calls=made["calls"],
                          grade_=found, answer=11.44 if task_id == "beam-frequency" else None)


@pytest.mark.parametrize("task_id", TASKS)
def test_a_recording_goes_through_json_and_replays_alike(task_id, tmp_path):
    made = recorded(task_id, tmp_path / "first")
    recording.write(tmp_path / "run.json", made)
    again = recording.read(tmp_path / "run.json")
    assert again == made
    found, mismatches = recording.replay(again)
    assert mismatches == [] and found.passed, [c for c in found.checks if not c.passed]
    assert [(c.name, c.passed) for c in found.checks] == [
        (row["name"], row["passed"]) for row in made["grade"]["checks"]]


def test_the_answer_comes_from_the_recording(tmp_path):
    made = recorded("beam-frequency", tmp_path)
    found, _ = recording.replay(made)
    [answer] = [c for c in found.checks if c.name == "the answer"]
    assert answer.passed and answer.value == 11.44
    assert answer.detail.endswith("(from the recording)")


def test_preview_tokens_are_mapped_to_the_replayed_ones(tmp_path):
    pytest.importorskip("ezdxf")
    made = as_recording(TASKS["dxf-portal"], REFERENCES["dxf-portal"]())
    for call in made["calls"]:
        for holder in (call, call["arguments"]):
            if "preview" in holder:
                holder["preview"] = "0123456789abcdef"  # another run's
    session, mismatches = recording.play(made, tmp_path)
    assert mismatches == [] and len(session.project.members) == 4
    # Without the preview's token, the apply is refused, and replay says so.
    for call in made["calls"]:
        call.pop("preview", None)
    _, mismatches = recording.play(made, tmp_path)
    assert any("import_dxf" in m for m in mismatches)


def test_a_call_whose_error_differs_is_a_mismatch(tmp_path):
    made = recorded("simple-beam", tmp_path)
    made["calls"][0]["error"] = True
    made["calls"].append({"tool": "delete_rows", "error": False,
                          "arguments": {"table": "supports", "keys": [99]}})
    made["grade"]["checks"][0]["passed"] = False
    _, mismatches = recording.replay(made)
    assert len(mismatches) == 3 and "span" in mismatches[2]


def test_an_out_of_date_or_unreadable_recording_is_reported(tmp_path):
    made = recorded("simple-beam", tmp_path)
    made["task_version"] += 1
    with pytest.raises(recording.OutOfDate, match="record it again, or update it"):
        recording.replay(made)
    for wrong in ({}, {**made, "version": 2}, {**made, "calls": [{"tool": 1}]},
                  {**made, "task": "no-such-task"}):
        with pytest.raises(recording.RecordingError):
            recording.replay(wrong)
    (tmp_path / "notes.json").write_text("not json", encoding="utf-8")
    with pytest.raises(recording.RecordingError):
        recording.read(tmp_path / "notes.json")


@pytest.mark.parametrize("path", ["../outside.json", "{outside}", "x\0y"])
def test_replay_runs_no_call_on_a_path_outside_the_folder(tmp_path, path):
    folder = tmp_path / "task"
    folder.mkdir()
    made = as_recording(TASKS["simple-beam"], [("save_project", {"path": path})])
    made["calls"][0]["error"] = True
    _, mismatches = recording.play(made, folder)
    assert mismatches == [] and list(tmp_path.iterdir()) == [folder]


def test_a_path_outside_the_folder_is_refused_and_not_kept(tmp_path):
    session = ProjectSession(templates.blank())
    folder = tmp_path / "task"
    folder.mkdir()
    box = Toolbox(session, workdir=folder)
    for path in (str(tmp_path / "elsewhere.json"), "..", "sub/../../x.json"):
        result, outside = recording.call_tool(box, folder, "save_project", {"path": path})
        assert outside and result == {"error": recording.OUTSIDE_ERROR}
        kept = recording.entry("save_project", {"path": path}, result, folder, outside)
        assert kept["arguments"] == {"path": "{outside}"} and kept["error"]
    result, outside = recording.call_tool(box, folder, "save_project", {"path": "in.json"})
    assert not outside and (folder / "in.json").is_file()


def test_the_task_folder_is_scrubbed_in_every_spelling(tmp_path):
    folder = tmp_path / "Task Folder"
    native = str(folder)
    forward = native.replace("\\", "/")
    escaped = native.replace("\\", "\\\\")
    for spelling in (native, forward, escaped, native.upper(), forward.lower()):
        found = recording.scrub({"a": [f"see {spelling}, then", spelling], spelling: 1}, folder)
        assert found == {"a": ["see {folder}, then", "{folder}"], "{folder}": 1}, spelling
    # A folder whose name only starts the same is another folder.
    assert recording.scrub(native + "-other", folder) == native + "-other"
    kept = recording.entry("read_file", {"path": str(folder / "a" / "b.csv")}, {}, folder)
    assert kept["arguments"]["path"] == "{folder}/a/b.csv"


def refused(tmp_path, text, kind):
    made = as_recording(TASKS["simple-beam"],
                        [("add_study", {"kind": "static", "name": text})])
    with pytest.raises(recording.Leak) as caught:
        recording.write(tmp_path / "out" / "run.json", made)
    assert caught.value.kind == kind and text not in str(caught.value)
    assert not (tmp_path / "out").exists()


def test_a_recording_with_a_secret_is_not_written(tmp_path):
    for kind, secrets in SECRETS.items():
        for secret in secrets:
            refused(tmp_path, f"see {secret} here", kind)


def test_a_recording_with_the_home_folder_or_user_name_is_not_written(tmp_path, monkeypatch):
    home = tmp_path / "people" / "quokkaperson"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(getpass, "getuser", lambda: "Quokka")
    native = str(home)
    for spelling in (native, native.replace("\\", "/"), native.upper()):
        refused(tmp_path, f"in {spelling}", "the home folder's path")
    refused(tmp_path, "made by quokka", "the user name")
    refused(tmp_path, "C:/x/QUOKKA/y", "the user name")
    assert recording.leaks("quokkas and Quokka2") is None  # not the whole word


@pytest.mark.parametrize("path", [p for p in ROOT.rglob("*") if p.is_file()],
                         ids=lambda p: p.name)
def test_nothing_personal_is_among_the_eval_data(path):
    assert recording.leaks(path.read_text(encoding="utf-8")) is None


@pytest.mark.skipif(not RECORDED, reason="no live run is recorded yet")
@pytest.mark.parametrize("path", RECORDED or [None], ids=lambda p: p.name if p else "none")
def test_a_recorded_run_replays_alike(path):
    made = recording.read(path)
    needs = NEEDS.get(made.get("task"))
    if needs:
        pytest.importorskip(needs)
    _, mismatches = recording.replay(made)
    assert mismatches == []


def test_every_recorded_file_is_one():
    for path in RECORDED:
        assert json.loads(path.read_text(encoding="utf-8"))["format"] == recording.FORMAT
