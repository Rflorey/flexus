"""docs/design/tools/render_mockups.py, which draws the mockups' reference pictures with
headless Edge: its WebP pictures are at the board's own size whatever scale it drew at.
Drawing needs Edge and Node, so only what it does with a picture is tested here."""

import importlib.util
from pathlib import Path

import pytest

Image = pytest.importorskip("PIL.Image", reason="the tool needs Pillow, which matplotlib brings")

TOOL = Path(__file__).resolve().parents[1] / "docs" / "design" / "tools" / "render_mockups.py"


def tool():
    spec = importlib.util.spec_from_file_location("render_mockups", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("scale", [2.0, 1.25])
def test_a_webp_is_the_boards_own_size_whatever_the_scale(tmp_path, scale):
    """--webp brings the picture back to 1x, as ../reference has them: halved from 2x, and
    from 1.25 (review: it halved whatever --scale was, so 1.25 gave pictures at 0.625)."""
    from PIL import features

    if not features.check("webp"):
        pytest.skip("this Pillow writes no WebP")
    png = tmp_path / "settings-daylight.png"
    Image.new("RGB", (round(960 * scale), round(640 * scale)), (37, 99, 235)).save(png)
    with Image.open(tool().webp(png, scale)) as picture:
        assert picture.size == (960, 640) and picture.format == "WEBP"
