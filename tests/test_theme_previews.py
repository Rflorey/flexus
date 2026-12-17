"""docs/design/tools/theme_previews.py, which makes the pictures the theme cards of Settings ▸
Appearance show from the design's 3D renders: a fifth of their size, the same from the same
renders, and only from renders of the design's size."""

import hashlib
import importlib.util
from pathlib import Path

import pytest

Image = pytest.importorskip("PIL.Image", reason="the tool needs Pillow, which matplotlib brings")

TOOL = Path(__file__).resolve().parents[1] / "docs" / "design" / "tools" / "theme_previews.py"
LOOKS = ("daylight", "drafting", "graphite", "midnight")


def tool():
    spec = importlib.util.spec_from_file_location("theme_previews", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def renders(folder, size=(1800, 1100)):
    """A render of each look, of ``size``: a colour of its own, with a stripe."""
    folder.mkdir()
    for index, look in enumerate(LOOKS):
        image = Image.new("RGB", size, (40 * index, 200 - 40 * index, 90))
        image.paste((255, 255, 255), (0, 0, size[0] // 2, 20))
        image.save(folder / f"fea-{look}.png")
    return folder


def test_the_pictures_are_a_fifth_of_the_renders_and_the_same_each_time(tmp_path):
    made = tool()
    source = renders(tmp_path / "renders")
    digests = made.make(source, tmp_path / "once")
    made.make(source, tmp_path / "twice")
    for index, look in enumerate(LOOKS):
        assert digests[look] == hashlib.sha256((source / f"fea-{look}.png").read_bytes()
                                               ).hexdigest()
        with Image.open(tmp_path / "once" / f"{look}.png") as picture:
            assert (picture.size, picture.mode) == ((360, 220), "RGB")
            assert picture.getpixel((300, 150)) == (40 * index, 200 - 40 * index, 90)
        assert ((tmp_path / "once" / f"{look}.png").read_bytes()
                == (tmp_path / "twice" / f"{look}.png").read_bytes())
    assert set(made.MADE_FROM) == set(LOOKS)


def test_a_render_not_of_the_designs_size_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="1800 by 1100"):
        tool().make(renders(tmp_path / "renders", (1600, 1000)), tmp_path / "out")
