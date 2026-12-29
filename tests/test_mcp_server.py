"""flexus mcp: the agent's tools over MCP (flexus.mcp.server). No window. Skipped without the
MCP SDK, which the mcp extra installs."""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from mcp import Client, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402
from mcp.types import ImageContent  # noqa: E402

from made_files import write_photo  # noqa: E402

import flexus  # noqa: E402
from flexus.app import templates  # noqa: E402
from flexus.app.agent import Toolbox  # noqa: E402
from flexus.app.session import ProjectSession  # noqa: E402
from flexus.core import units  # noqa: E402
from flexus.io import native_json  # noqa: E402
from flexus.mcp.server import INSTRUCTIONS, build_server  # noqa: E402

SRC = Path(flexus.__file__).resolve().parents[1]
DESTRUCTIVE = {"delete_rows", "delete_study", "new_project", "open_project", "save_project",
               "export_csv"}
IDEMPOTENT = {"set_units": True, "set_analysis_settings": True, "generate_combinations": True,
              "set_design_code": True, "take_study_lengths": True,
              "undo": False, "redo": False}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def default_units():
    yield
    units.use(None)


@pytest.fixture
def box(tmp_path):
    return Toolbox(ProjectSession(templates.blank()), workdir=tmp_path)


def connect(box, **options):
    return Client(build_server(box), raise_exceptions=True, **options)


async def ok(client, name, /, **arguments):
    result = await client.call_tool(name, arguments)
    assert not result.is_error, result.content[0].text
    assert json.loads(result.content[0].text) == result.structured_content
    return result.structured_content


@pytest.mark.anyio
async def test_the_tools_are_the_toolbox_s(box):
    async with connect(box) as client:
        listed = (await client.list_tools()).tools
    assert [(t.name, t.description, t.input_schema) for t in listed] == [
        (t.name, t.description, t.input_schema) for t in box.tools]
    assert len({t.title for t in listed}) == len(listed) and all(t.title for t in listed)
    assert all(t.output_schema is None for t in listed)
    for tool, mine in zip(listed, box.tools, strict=True):
        hints = tool.annotations
        assert hints.open_world_hint is False, tool.name
        assert hints.read_only_hint is (mine.kind == "read"), tool.name
        assert hints.destructive_hint == (
            None if mine.kind == "read" else tool.name in DESTRUCTIVE), tool.name
        assert hints.idempotent_hint == IDEMPOTENT.get(tool.name), tool.name
    assert DESTRUCTIVE | set(IDEMPOTENT) <= {t.name for t in listed}


@pytest.mark.anyio
@pytest.mark.parametrize("mode", ["legacy", "auto"])
async def test_the_session_starts_with_the_instructions(box, mode):
    async with connect(box, mode=mode) as client:
        assert client.instructions == INSTRUCTIONS
        assert client.server_info.name == "flexus"
        assert client.server_info.version == flexus.__version__


@pytest.mark.anyio
async def test_a_result_is_the_toolbox_s(box):
    async with connect(box) as client:
        result = await client.call_tool("describe_project", {})
    assert not result.is_error
    expected = box.call("describe_project", {})
    assert result.structured_content == json.loads(json.dumps(expected))
    assert result.content[0].text == json.dumps(expected, ensure_ascii=False)


@pytest.mark.anyio
async def test_refusals_and_unknown_tools_are_errors_the_model_reads(box):
    async with connect(box) as client:
        for name, arguments in [("delete_study", {"study": 99}), ("undo", {}),
                                ("add_rows", {"table": "nodes"}), ("fly", {})]:
            result = await client.call_tool(name, arguments)
            assert result.is_error and result.structured_content is None, name
            assert result.content[0].text == box.call(name, arguments)["error"], name


@pytest.mark.anyio
async def test_a_bug_in_a_tool_is_reported_and_the_session_goes_on(box, caplog):
    def broken(arguments):
        raise RuntimeError("boom")

    tool = next(t for t in box.tools if t.name == "check_project")
    object.__setattr__(tool, "handler", broken)  # a Tool is frozen
    with caplog.at_level("INFO", logger="flexus.mcp"):
        async with connect(box) as client:
            result = await client.call_tool("check_project", {})
            assert result.is_error
            assert "went wrong inside Flexus" in result.content[0].text
            await ok(client, "describe_project")
    failed = [r for r in caplog.records if r.name == "flexus.mcp" and r.exc_info]
    assert [r.getMessage() for r in failed] == ["check_project: failed inside Flexus"]


@pytest.mark.anyio
async def test_the_log_has_names_and_outcomes_only(box, caplog):
    with caplog.at_level("INFO", logger="flexus.mcp"):
        async with connect(box) as client:
            await ok(client, "add_rows", table="nodes", rows=[{"x": 12.5}])
            await client.call_tool("open_project", {"path": "private-name"})
            await client.call_tool("private-name", {})
    assert [r.getMessage() for r in caplog.records if r.name == "flexus.mcp"] == [
        "add_rows: done", "open_project: refused", "(unknown tool): refused"]


@pytest.mark.anyio
async def test_text_that_cant_be_sent_is_replaced(box):
    box.session.project.title = "half \ud800 a pair"  # as a project file can hold
    async with connect(box) as client:
        described = await ok(client, "describe_project")
    assert "half ? a pair" in json.dumps(described)


@pytest.mark.anyio
async def test_a_cantilever_built_run_and_read(box):
    async with connect(box) as client:
        await ok(client, "add_rows", table="nodes", rows=[{"x": 0}, {"x": 3}])
        await ok(client, "add_rows", table="members",
                 rows=[{"start": 1, "end": 2, "section": "Rect 100x200", "material": "Steel"}])
        await ok(client, "add_rows", table="supports", rows=[
            {"node": 1, **dict.fromkeys(("ux", "uy", "uz", "rx", "ry", "rz"), True)}])
        await ok(client, "add_rows", table="node_loads", rows=[{"node": 2, "fz": -10}])
        ran = (await ok(client, "run_studies", studies=[1]))["studies"]
        assert ran[0]["state"] == "Finished"
        got = await ok(client, "get_results", study=1, table="Displacements", keys=[2])
    assert got["headings"][3] == "uz (mm)"
    # PL^3 / 3EI in mm, about either axis of the 100 x 200 mm section
    steel = box.session.project.materials["Steel"]
    deflections = [10e3 * 3**3 / (3 * steel.E * inertia) * 1000
                   for inertia in (0.1 * 0.2**3 / 12, 0.2 * 0.1**3 / 12)]
    tip = -float(got["rows"][0][3])
    assert any(tip == pytest.approx(d, rel=1e-3) for d in deflections), (tip, deflections)


def environment():
    return {"PYTHONPATH": str(SRC), "PYTHONDONTWRITEBYTECODE": "1"}


@pytest.mark.anyio
async def test_an_mcp_client_drives_the_command(tmp_path):
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "flexus", "mcp", "--workdir", str(tmp_path)],
        env=environment(), cwd=tmp_path)
    unreadable = []

    async def watch(message):
        if isinstance(message, Exception):  # a line of standard output that isn't protocol
            unreadable.append(message)

    with open(tmp_path / "log.txt", "w", encoding="utf-8") as log:
        async with Client(stdio_client(params, errlog=log), message_handler=watch) as client:
            assert len((await client.list_tools()).tools) == len(Toolbox(
                ProjectSession(templates.blank())).tools)
            await ok(client, "add_rows", table="nodes", rows=[{"x": 1}])
            saved = await ok(client, "save_project", path="private-model")
    assert unreadable == []
    assert Path(saved["saved"]) == tmp_path / "private-model.json"
    assert len(native_json.load(tmp_path / "private-model.json").nodes) == 1
    log = (tmp_path / "log.txt").read_text(encoding="utf-8")
    assert "flexus mcp: save_project: done" in log and "private-model" not in log


def test_the_command_writes_only_protocol_and_exits_0_when_the_client_closes(tmp_path):
    def request(number, method, params):
        return {"jsonrpc": "2.0", "id": number, "method": method, "params": params}

    def call(number, name, arguments):
        return request(number, "tools/call", {"name": name, "arguments": arguments})

    messages = [
        request(1, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                  "clientInfo": {"name": "test", "version": "0"}}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        call(2, "add_rows", {"table": "nodes", "rows": [{"x": 1}]}),
        call(3, "save_project", {"path": "model"}),
    ]
    server = subprocess.Popen(
        [sys.executable, "-m", "flexus", "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, cwd=tmp_path, env={**os.environ, **environment()},
        encoding="utf-8")
    try:
        replies = []
        for message in messages:
            server.stdin.write(json.dumps(message) + "\n")
            server.stdin.flush()
            if "id" in message:
                replies.append(json.loads(server.stdout.readline()))
        rest, log = server.communicate(timeout=60)  # closes standard input
    finally:
        if server.poll() is None:
            server.kill()
            server.communicate()
    assert server.returncode == 0, log
    assert rest == "" and "Traceback" not in log
    assert [reply["id"] for reply in replies] == [1, 2, 3]
    assert replies[0]["result"]["instructions"] == INSTRUCTIONS
    assert not any(reply["result"].get("isError") for reply in replies[1:])
    assert (tmp_path / "model.json").exists()


@pytest.mark.anyio
async def test_the_tools_that_read_and_import_say_what_they_may_do(box):
    async with connect(box) as client:
        listed = {t.name: t for t in (await client.list_tools()).tools}
    for name, read_only in (("list_folder", True), ("read_file", True),
                            ("import_tables", False), ("import_dxf", False)):
        hints = listed[name].annotations
        assert hints.read_only_hint is read_only, name
        assert hints.destructive_hint == (None if read_only else False), name


@pytest.mark.anyio
async def test_a_picture_is_sent_as_an_image_after_the_text(box, tmp_path):
    pytest.importorskip("PIL")
    write_photo(tmp_path / "p.png", exif=False)
    async with connect(box) as client:
        result = await client.call_tool("read_file", {"path": "p.png"})
    assert not result.is_error
    text, image = result.content
    assert isinstance(image, ImageContent) and image.mime_type == "image/png"
    assert base64.b64decode(image.data).startswith(b"\x89PNG")
    assert json.loads(text.text) == result.structured_content
    assert "images" not in result.structured_content and image.data not in text.text
