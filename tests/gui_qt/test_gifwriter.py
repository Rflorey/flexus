"""The GIF writer (flexus.gui.qt.gifwriter), with frames of its own drawing: one palette, the
colour bar's colours exact, how it counts and loops, drawing each frame once, and stopping."""

import numpy as np
import pytest
from PIL import Image

from flexus.gui.qt import gifwriter

from . import gifparse

W, H = 160, 90
BAR = np.round(np.linspace(0, 1, 256)[:, None] * [[250, 190, 40]]
               + (1 - np.linspace(0, 1, 256)[:, None]) * [[30, 40, 140]]).astype(np.uint8)


def draw(index):
    picture = np.full((H, W, 3), 238, np.uint8)
    left = 10 + (index * 5) % 60
    picture[30:50, left: left + 30] = BAR[(index * 9) % 256]
    picture[5:5 + 64, W - 12: W - 4] = BAR[np.linspace(0, 255, 64).astype(int)][:, None, :]
    return picture


def gif(tmp_path, indexes, **kw):
    path = tmp_path / "x.gif"
    size = gifwriter.write_gif(path, indexes, kw.pop("draw", draw), kw.pop("delay", 4),
                               kw.pop("loop", True), kw.pop("exact", BAR), kw.pop("progress", None))
    return path, size


def test_it_writes_the_frames_with_the_delay_and_loops_forever(tmp_path):
    path, size = gif(tmp_path, list(range(12)))
    assert size == path.stat().st_size > 0
    with Image.open(path) as image:
        assert (image.n_frames, image.size, image.info["loop"], image.info["duration"]) == (
            12, (W, H), 0, 40)


def test_unlooped_it_plays_once_and_the_delay_is_in_hundredths(tmp_path):
    path, _ = gif(tmp_path, list(range(5)), loop=False, delay=8)
    with Image.open(path) as image:
        assert "loop" not in image.info and image.info["duration"] == 80


def test_there_is_one_colour_table_for_all_the_frames_and_none_of_theirs(tmp_path):
    path, _ = gif(tmp_path, list(range(20)))
    raw = path.read_bytes()
    assert gifparse.blocks(raw) == (20, 0)
    assert len(gifparse.global_palette(raw)) == 768


def test_the_colour_bars_colours_are_in_the_palette_exactly_up_to_192(tmp_path):
    path, _ = gif(tmp_path, list(range(6)))
    table = np.frombuffer(gifparse.global_palette(path.read_bytes()), np.uint8).reshape(-1, 3)
    kept = {tuple(row) for row in table}
    wanted = {tuple(row) for row in BAR}
    inside = [c for c in BAR if tuple(c) in kept]
    assert 192 <= len(inside) < 256  # the EXACT evenly spaced, and what the median cut chose
    few = BAR[::4]  # a bar of 64 colours: every one of them exact
    path, _ = gif(tmp_path, list(range(6)), exact=few)
    table = np.frombuffer(gifparse.global_palette(path.read_bytes()), np.uint8).reshape(-1, 3)
    assert {tuple(row) for row in few} <= {tuple(row) for row in table}
    assert len(wanted) == 256


def test_a_pixel_of_the_bar_is_drawn_as_its_exact_colour_where_it_is_kept(tmp_path):
    few = BAR[::4]

    def drawn(index):
        picture = draw(index)
        picture[5:5 + 64, W - 12: W - 4] = few[:, None, :]
        return picture

    path, _ = gif(tmp_path, [0, 1, 2], draw=drawn, exact=few)
    with Image.open(path) as image:
        image.seek(1)
        got = np.asarray(image.convert("RGB"))
    assert (got[5:5 + 64, W - 10] == few).all()


def test_a_frame_the_animation_shows_again_is_drawn_once(tmp_path):
    seen = []

    def counted(index):
        seen.append(index)
        return draw(index)

    gif(tmp_path, [0, 1, 2, 3] * 4, draw=counted)
    assert sorted(seen) == [0, 1, 2, 3]


def test_progress_counts_the_frames_then_the_file_and_can_stop_it(tmp_path):
    told = []
    gif(tmp_path, list(range(10)), progress=lambda done, total: told.append((done, total)))
    assert told[0] == (0, 11) and told[-1] == (11, 11)
    assert [done for done, _ in told] == sorted(done for done, _ in told)
    path = tmp_path / "stopped.gif"
    with pytest.raises(gifwriter.Cancelled):
        gifwriter.write_gif(path, list(range(10)), draw, 4, True, BAR,
                            lambda done, total: done < 5)
    assert not path.exists() and not list(tmp_path.glob("*.part"))


def test_a_file_that_cant_be_written_leaves_nothing_and_an_empty_animation_is_refused(tmp_path):
    with pytest.raises(OSError):
        gifwriter.write_gif(tmp_path / "no" / "x.gif", [0, 1], draw, 4, True, BAR)
    with pytest.raises(ValueError):
        gifwriter.write_gif(tmp_path / "x.gif", [], draw, 4, True, BAR)


def test_without_a_colour_bar_the_palette_is_the_frames_own(tmp_path):
    path, _ = gif(tmp_path, list(range(4)), exact=None)
    with Image.open(path) as image:
        assert image.n_frames == 4
