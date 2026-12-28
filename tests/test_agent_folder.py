"""The agent's tools that read the user's files (flexus.app.agent.folder). Those that need a
library of the files extra skip without it."""

import base64
import json
import sys

import pytest
from made_files import write_frame_dxf, write_pdf, write_photo, write_xlsx

from flexus.app import templates
from flexus.app.agent import Toolbox
from flexus.app.agent.common import MOST_IMAGE_CHARS, MOST_IMAGES, with_images
from flexus.app.session import ProjectSession
from flexus.core import units
from flexus.io import native_json


@pytest.fixture(autouse=True)
def default_units():
    yield
    units.use(None)


@pytest.fixture
def box(tmp_path):
    return Toolbox(ProjectSession(templates.blank()), workdir=tmp_path)


def ok(box, name, /, **arguments):
    result = box.call(name, arguments)
    assert "error" not in result, result["error"]
    assert len(json.dumps({k: v for k, v in result.items() if k != "images"})) <= 20_000
    return result


def refused(box, name, /, **arguments):
    result = box.call(name, arguments)
    assert list(result) == ["error"], result
    return result["error"]


def files(result):
    return {row[0]: row[1:] for row in result["files"]}


def test_a_folder_s_kinds_hidden_files_and_depth(box, tmp_path):
    native_json.save(templates.EXAMPLES["Cantilever beam"](), tmp_path / "beam.json")
    (tmp_path / "other.json").write_text("{}")
    (tmp_path / "n.csv").write_text("Node,X\n1,0\n")
    for name in ("old.xls", "plan.dwg", "readme.txt", ".hidden"):
        (tmp_path / name).write_text("x")
    for folder in (".git", "__pycache__", "node_modules", "calcs/deep/deeper"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "calcs" / "a.csv").write_text("X\n1\n")
    (tmp_path / "calcs" / "deep" / "b.csv").write_text("X\n1\n")

    result = ok(box, "list_folder")
    listed = files(result)
    assert {name: row[0] for name, row in listed.items()} == {
        "beam.json": "project", "n.csv": "table", "old.xls": "table", "other.json": "other",
        "plan.dwg": "drawing", "readme.txt": "other", "calcs/a.csv": "table",
        "calcs/deep": "folder"}
    assert listed["n.csv"][1] == (tmp_path / "n.csv").stat().st_size and "T" in listed["n.csv"][2]
    assert "save it as .xlsx" in listed["old.xls"][3] and "as DXF" in listed["plan.dwg"][3]
    assert result["peeks"]["beam.json"]["rows"]["nodes"] == 2
    assert result["peeks"]["n.csv"]["sheets"] == [
        {"sheet": "n", "rows": 2, "first_row": ["Node", "X"]}]
    assert set(result["peeks"]) == {"beam.json", "n.csv", "calcs/a.csv"}
    assert "calcs" in files(ok(box, "list_folder", depth=1))
    assert "calcs/deep/b.csv" in files(ok(box, "list_folder", depth=3))
    assert "peeks" not in ok(box, "list_folder", peek=False)
    assert "is a file" in refused(box, "list_folder", path="n.csv")
    assert "no file or folder" in refused(box, "list_folder", path="nowhere")


def test_a_long_folder_is_capped_and_paged(box, tmp_path):
    for i in range(320):
        (tmp_path / f"f{i:03}.txt").write_text("x")
    first = ok(box, "list_folder")
    assert len(first["files"]) == 300 and first["more"] == 20 and first["next_offset"] == 300
    rest = ok(box, "list_folder", offset=300)
    assert [row[0] for row in rest["files"]] == [f"f{i:03}.txt" for i in range(300, 320)]
    assert "more" not in rest


def test_peeks_of_files_from_the_extra_and_of_one_that_cant_be_read(box, tmp_path):
    for module in ("openpyxl", "ezdxf", "pypdfium2", "PIL"):
        pytest.importorskip(module)
    write_xlsx(tmp_path / "t.xlsx", {"A": [["X"], [1]], "B": []})
    write_frame_dxf(tmp_path / "f.dxf")
    write_pdf(tmp_path / "s.pdf", ["one", "two"])
    write_photo(tmp_path / "p.jpg")
    (tmp_path / "bad.xlsx").write_bytes(b"broken")
    peeks = ok(box, "list_folder")["peeks"]
    assert [s["rows"] for s in peeks["t.xlsx"]["sheets"]] == [2, 0]
    assert peeks["f.dxf"] == {"unit": "mm", "layers": {"COLS": 2, "BEAM": 2}}
    assert peeks["s.pdf"] == {"pages": 2} and peeks["p.jpg"] == {"pixels": [400, 200]}
    assert "couldn't be read" in peeks["bad.xlsx"]["problem"]


def test_reading_a_table(box, tmp_path):
    (tmp_path / "n.csv").write_text("Demo frame\n\nNode,X (mm)\n"
                                    + "".join(f"{i},{i * 100}\n" for i in range(1, 8)))
    result = ok(box, "read_file", path="n.csv", limit=4)
    assert result["header_row"] == 3 and result["total_rows"] == 10
    assert result["rows"][2] == {"row": 3, "cells": ["Node", "X (mm)"]}
    assert result["next_offset"] == 4
    last = ok(box, "read_file", path="n.csv", offset=8)
    assert [r["row"] for r in last["rows"]] == [9, 10] and "next_offset" not in last
    assert "no sheet 'x'" in refused(box, "read_file", path="n.csv", sheet="x")


def test_reading_a_drawing(box, tmp_path):
    pytest.importorskip("ezdxf")
    write_frame_dxf(tmp_path / "f.dxf")
    result = ok(box, "read_file", path="f.dxf")
    assert result["unit"] == "mm" and result["extents"]["max"] == [6000, 4000, 0]
    layers = {layer["layer"]: layer for layer in result["layers"]}
    assert layers["COLS"]["entities"] == {"LINE": 2}
    assert layers["NOTES"]["skipped"] == {"TEXT": 1} and layers["NOTES"]["segments"] == 0
    beam = ok(box, "read_file", path="f.dxf", layer="BEAM", limit=1)
    assert beam["segments"] == [[0, 4000, 0, 3000, 4000, 0]] and beam["next_offset"] == 1
    assert "no layer" in refused(box, "read_file", path="f.dxf", layer="X")
    write_frame_dxf(tmp_path / "u.dxf", units=0)
    assert "says no unit" in ok(box, "read_file", path="u.dxf")["unit_note"]


def test_reading_a_document(box, tmp_path):
    pytest.importorskip("pypdfium2")
    pytest.importorskip("PIL")
    write_pdf(tmp_path / "s.pdf", [f"page {i}" for i in range(1, 8)])
    result = ok(box, "read_file", path="s.pdf")
    assert result["total_pages"] == 7
    assert [p["page"] for p in result["pages"]] == [1, 2, 3, 4, 5]
    assert [p["text"] for p in ok(box, "read_file", path="s.pdf", pages="6-7,1")["pages"]] == [
        "page 6", "page 7", "page 1"]
    pictures = ok(box, "read_file", path="s.pdf", as_images=True, region=[0, 0, 0.5, 0.5])
    assert pictures["pages"] == [1, 2, 3, 4] and len(pictures["images"]) == 4
    assert "at most 4" in refused(box, "read_file", path="s.pdf", as_images=True, pages="1-5")
    assert "pages 1 to 7" in refused(box, "read_file", path="s.pdf", pages="8")
    assert "as_images" in refused(box, "read_file", path="s.pdf", region=[0, 0, 1, 1])


def test_reading_an_image(box, tmp_path):
    pytest.importorskip("PIL")
    write_photo(tmp_path / "p.jpg")
    result = ok(box, "read_file", path="p.jpg")
    assert result["pixels"] == [400, 200]
    image, = result["images"]
    assert image["media_type"] == "image/png"
    assert base64.b64decode(image["data"]).startswith(b"\x89PNG")
    assert "left below right" in refused(box, "read_file", path="p.jpg", region=[1, 0, 0, 1])


def test_reading_a_project_without_opening_it(box, tmp_path):
    native_json.save(templates.EXAMPLES["Cantilever beam"](), tmp_path / "beam.json")
    before = box.session.revision
    result = ok(box, "read_file", path="beam.json")
    assert result["rows"]["members"] == 1 and result["studies"] and result["units"]
    assert box.session.revision == before
    (tmp_path / "other.json").write_text("[1]")
    (tmp_path / "notes.txt").write_text("x")
    assert "isn't a Flexus project" in refused(box, "read_file", path="other.json")
    assert "can't read .txt" in refused(box, "read_file", path="notes.txt")
    assert "is a folder" in refused(box, "read_file", path=".")


def test_pictures_are_kept_whole_and_capped():
    picture = {"media_type": "image/png", "data": "A" * 100_000}
    result = with_images({"images": [picture]})
    assert result["images"] == [picture]  # not cut, though past the result's limit
    many = with_images({"images": [picture] * (MOST_IMAGES + 1)})
    assert len(many["images"]) == MOST_IMAGES and "1 of 5" in many["images_left_out"]
    large = {"media_type": "image/png", "data": "A" * (MOST_IMAGE_CHARS // 2 + 1)}
    result = with_images({"images": [large, large, picture]})
    assert len(result["images"]) == 1 and "2 of 3" in result["images_left_out"]


def test_anthropics_sign_in_files_and_the_settings_are_not_read(box, tmp_path, monkeypatch):
    signed = tmp_path / "work" / "anthropic"
    (signed / "credentials").mkdir(parents=True)
    (signed / "credentials" / "default.json").write_text('{"token": "secret"}')
    ini = tmp_path / "work" / "flexus.ini"
    ini.write_text("[assistant]\n")
    (tmp_path / "work" / "loads.csv").write_text("a,b\n1,2\n")
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(signed))
    monkeypatch.setenv("FLEXUS_SETTINGS", str(ini))
    box.workdir = tmp_path / "work"
    for path in ("anthropic/credentials/default.json", "anthropic", "anthropic/credentials",
                 "anthropic/../anthropic/credentials/default.json",
                 "anthropic/credentials/no-such.json"):
        for tool in ("read_file", "list_folder"):
            assert "sign-in files" in refused(box, tool, path=path)
    for tool in ("open_project", "save_project"):
        assert "sign-in files" in refused(box, tool, path="anthropic/credentials/default.json")
    assert "settings" in refused(box, "read_file", path="flexus.ini")
    listed = ok(box, "list_folder", path=".", depth=4)
    assert [row[0] for row in listed["files"]] == ["loads.csv"]


def test_a_link_into_anthropics_folder_is_refused_and_not_listed(box, tmp_path, monkeypatch):
    signed = tmp_path / "anthropic"
    signed.mkdir()
    (signed / "default.json").write_text("{}")
    work = tmp_path / "work"
    work.mkdir()
    try:
        (work / "shortcut").symlink_to(signed, target_is_directory=True)
        (work / "key.json").symlink_to(signed / "default.json")
    except OSError:
        pytest.skip("this account may not make links")
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(signed))
    box.workdir = work
    assert "sign-in files" in refused(box, "list_folder", path="shortcut")
    assert "sign-in files" in refused(box, "read_file", path="key.json")
    assert ok(box, "list_folder", path=".")["files"] == []


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows'")
def test_a_junction_into_anthropics_folder_is_refused_and_not_listed(box, tmp_path,
                                                                     monkeypatch):
    signed = tmp_path / "anthropic"
    signed.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    import _winapi

    _winapi.CreateJunction(str(signed), str(work / "shortcut"))
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(signed))
    box.workdir = work
    assert "sign-in files" in refused(box, "list_folder", path="shortcut")
    assert ok(box, "list_folder", path=".")["files"] == []
