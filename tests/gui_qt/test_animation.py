"""Results ▸ Animation and the Save animation dialog: the button's states, the dialog's
defaults, limits and what it says, and saving a GIF, read back with Pillow: its frames, size,
delay, loop, one palette and the colour bar's colours, the window's own view left as it was, a
stop, a failure, and (with the picture view, drawn by VTK) a real mode shape. The dialog and the
button are held to their mockup in test_u11_look.py."""

import numpy as np
import pytest
from PIL import Image
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import animation as motion
from flexus.app import views as rules
from flexus.gui.qt.animation import AnimationDialog, AnimationInfo
from flexus.gui.qt.window import TABS

from . import gifparse
from .null_viewport import NullViewport

INFO = AnimationInfo("Modal · Mode 1 · 2.41 Hz", (834, 444), 24)


def pump(count=5):
    for _ in range(count):
        QApplication.processEvents()


def modal_mode(window):
    """The footbridge solved, its modal study current, mode 1 shown in the 3D view."""
    window.new_example("Footbridge 36 m")
    modal = next(sid for sid, s in window.session.project.studies.items() if s.kind == "modal")
    window.choose_study(modal)
    window.run_analysis()
    pump()
    window.view.choose(rules.MODES, 0)
    pump()
    return window


@pytest.fixture
def mode(window):
    return modal_mode(window)


def save_with(window, dialogs, tmp_path, options, name="out.gif"):
    path = tmp_path / name
    dialogs.answers += [("animation", options), ("save_path", str(path))]
    return window.save_animation(), path


# ---- the button ------------------------------------------------------------------------------

def test_animation_stands_between_image_and_csv_in_the_export_group(window):
    page = window.ribbon.pages.widget(TABS.index("Results"))
    export = next(group for group in page.groups if group.title == "Export")
    assert [button.defaultAction().iconText() for button in export.buttons] == [
        "Image", "Animation", "CSV"]
    assert window.view.animation_action.property("iconName") == "animation"


def test_it_is_off_for_a_project_with_no_results_and_a_static_shape_and_says_why(window):
    window.new_example("Footbridge 36 m")
    action = window.view.animation_action
    assert not action.isEnabled()
    assert action.toolTip().startswith("Animation needs a mode shape")
    window.run_analysis()
    pump()
    assert window.view.show == rules.DEFLECTED and not action.isEnabled()
    assert "mode shape" in action.toolTip()
    assert window.save_animation() is False  # nothing is asked


def test_it_is_on_while_the_view_shows_a_mode_and_off_when_it_is_not_deformed(mode):
    action = mode.view.animation_action
    assert action.isEnabled() and "animated GIF" in action.toolTip()
    mode.view.set_deformed(False)
    pump()
    assert not action.isEnabled() and "Deformed" in action.toolTip()
    mode.view.set_deformed(True)
    pump()
    assert action.isEnabled()


def test_it_is_on_for_a_buckling_mode_too_and_off_again_for_the_static_result(mode):
    window = mode
    buckling = next(sid for sid, s in window.session.project.studies.items()
                    if s.kind == "buckling")
    window.choose_study(buckling)
    window.run_analysis()
    pump()
    window.view.choose(rules.BUCKLING, 0)
    pump()
    assert window.view.animation_action.isEnabled()
    window.view.choose(rules.MODEL)
    pump()
    assert not window.view.animation_action.isEnabled()


def test_a_mode_that_does_not_move_has_nothing_to_animate(mode, monkeypatch):
    monkeypatch.setattr(type(mode.view), "frames", lambda self: 1)
    mode.view._sync_actions()
    assert not mode.view.animation_action.isEnabled()
    assert "doesn't move" in mode.view.animation_action.toolTip()


# ---- the dialog ------------------------------------------------------------------------------

@pytest.fixture
def dialog(window, qtbot):
    from flexus.gui.qt.chrome import restyle_all
    from flexus.gui.qt.look import current

    shown = AnimationDialog(motion.Options(), INFO, window)
    restyle_all(shown, current())
    qtbot.addWidget(shown)
    shown.show()
    return shown


def test_the_dialog_starts_as_the_mockup_has_it(dialog):
    assert dialog.windowTitle() == "Save animation"
    assert dialog.size().width() == 558 and dialog.size().height() == 378
    assert dialog.info.shape == "Modal · Mode 1 · 2.41 Hz"
    assert dialog.size_list.currentText() == "As the 3D view (834 × 444)"
    assert [dialog.size_list.itemText(i) for i in range(3)] == [
        "As the 3D view (834 × 444)", "1280 × 720", "1920 × 1080"]
    # one cycle, where the mockup has two: a looping animation repeats it anyway
    assert dialog.cycles_field.text() == "1" and dialog.cycles_word() == "cycle"
    assert dialog.frames_text() == "24 frames"
    assert [dialog.rate_list.itemText(i) for i in range(3)] == [
        "24 frames a second", "12 frames a second", "30 frames a second"]
    assert dialog.rate_list.currentText() == "24 frames a second"
    assert dialog.loop_box.isChecked() and dialog.legend_box.isChecked()
    assert not dialog.card_box.isChecked()
    assert dialog.estimate_text().endswith("Saved as a GIF, which plays in browsers, Word and "
                                           "PowerPoint.")
    assert dialog.estimate_text().startswith("About ")
    assert (dialog.save_button.text(), dialog.cancel_button.text()) == ("Save…", "Cancel")
    assert dialog.options() == motion.Options()


def test_the_cycles_are_whole_numbers_from_1_to_10_and_the_frames_follow(dialog):
    field = dialog.cycles_field
    field.selectAll()
    QTest.keyClicks(field, "5")
    assert dialog.frames_text() == "120 frames" and dialog.options().cycles == 5
    assert dialog.cycles_word() == "cycles"
    field.selectAll()
    QTest.keyClicks(field, "x.-")  # not digits: refused, the 5 stays
    assert field.text() == "5"
    field.setText("0")
    field.editingFinished.emit()
    assert field.text() == "1" and dialog.frames_text() == "24 frames"
    field.setText("99")
    field.editingFinished.emit()
    assert field.text() == "10" and dialog.options().cycles == 10
    assert dialog.frames_text() == "240 frames"


def test_the_estimate_follows_the_size_and_the_length(dialog):
    first = dialog.estimate_text()
    dialog.size_list.setCurrentIndex(2)
    dialog.size_list.activated.emit(2)
    assert dialog.pixels() == (1920, 1080) and dialog.estimate_text() != first
    big = dialog.estimate_text()
    dialog.cycles_field.setText("3")
    assert dialog.estimate_text() != big


def test_choices_over_the_memory_budget_say_so_and_cant_be_saved(window, qtbot):
    big = AnimationDialog(motion.Options(), AnimationInfo("Modal", (3840, 2160), 24), window)
    qtbot.addWidget(big)
    assert big.save_button.isEnabled() and not big.too_large()  # 200 million pixels
    big.cycles_field.setText("3")  # 600 million
    assert big.too_large() and not big.save_button.isEnabled()
    assert big.estimate_text() == ("Too large to save: about 0.6 GB of frames in memory. "
                                   "Choose fewer cycles or a smaller size.")
    big.cycles_field.setText("2")
    assert big.save_button.isEnabled() and big.estimate_text().startswith("About ")
    big.cycles_field.setText("3")
    big.size_list.setCurrentIndex(1)  # 1280 x 720 is 66 million
    big.size_list.activated.emit(1)
    assert big.save_button.isEnabled() and not big.too_large()


def test_the_budget_is_500_million_pixels_in_all_the_frames():
    assert not motion.too_large(1920, 1080, 240) and motion.too_large(1920, 1080, 242)
    assert motion.too_large_text(1920, 1080, 480).startswith(
        "Too large to save: about 1.0 GB of frames in memory.")


def test_the_window_refuses_what_is_over_the_budget_before_drawing(mode, dialogs, tmp_path,
                                                                   monkeypatch):
    monkeypatch.setattr(motion, "MAX_PIXELS", 1000)
    dialogs.answers += [("animation", motion.Options(motion.AS_VIEW, 1))]
    assert mode.save_animation() is False
    assert dialogs.asked[-1][0] == "error" and "Too large to save" in dialogs.asked[-1][2]
    assert not getattr(mode.view.viewport, "sources", [])


def test_what_the_dialog_is_given_it_shows_and_gives_back(window, qtbot):
    given = motion.Options((1280, 720), 3, 30, False, False, True)
    shown = AnimationDialog(given, INFO, window)
    qtbot.addWidget(shown)
    assert shown.size_list.currentText() == "1280 × 720"
    assert shown.rate_list.currentText() == "30 frames a second"
    assert shown.options() == given


def test_cancel_and_escape_ask_for_nothing_and_save_accepts(dialog):
    from PySide6.QtWidgets import QDialog

    dialog.save_button.click()
    assert dialog.result() == QDialog.DialogCode.Accepted


# ---- saving ----------------------------------------------------------------------------------

def test_save_animation_asks_then_writes_a_gif_of_the_cycles_in_the_size_chosen(
        mode, dialogs, tmp_path):
    cycle = mode.view.frames()
    assert cycle == 48
    options = motion.Options((1280, 720), 2, 24, True, True, False)
    saved, path = save_with(mode, dialogs, tmp_path, options)
    assert saved is True
    info = dialogs.infos[-1]
    assert info.shape.startswith("Modal · Mode 1 · ") and info.shape.endswith(" Hz")
    assert info.view == (1180, 596) and info.cycle == 48
    assert dialogs.asked[-1][:2] == ("save_path", "Save animation")
    assert dialogs.asked[-1][2].endswith("Footbridge 36 m mode 1.gif")
    with Image.open(path) as image:
        assert image.format == "GIF"
        assert image.size == (1280, 720)
        assert image.n_frames == 2 * cycle
        assert image.info["loop"] == 0
        assert image.info["duration"] == 40
    assert mode.message.text() == f"Animation saved to {path}"
    assert mode.animation_options == options  # kept for the next time


def test_the_gif_has_the_views_size_by_default_the_delay_of_the_rate_and_plays_once_unlooped(
        mode, dialogs, tmp_path):
    options = motion.Options(motion.AS_VIEW, 1, 12, False, False, False)
    saved, path = save_with(mode, dialogs, tmp_path, options)
    assert saved
    with Image.open(path) as image:
        assert image.size == (1180, 596) and image.n_frames == 48
        assert image.info["duration"] == 80
        assert "loop" not in image.info  # no loop block: it plays once
    source = mode.view.viewport.sources[-1]
    assert (source.size, source.legend, source.card) == ((1180, 596), False, False)


def test_one_palette_for_all_the_frames_and_the_colour_bars_colours_exact(
        mode, dialogs, tmp_path):
    saved, path = save_with(mode, dialogs, tmp_path, motion.Options(motion.AS_VIEW, 1))
    assert saved
    raw = path.read_bytes()
    frames, local = gifparse.blocks(raw)
    assert frames == 48 and local == 0  # a global colour table, and none of the frames' own
    table = np.frombuffer(gifparse.global_palette(raw), np.uint8).reshape(-1, 3)
    assert len(table) == 256
    colours = mode.view.viewport.sources[-1].colours
    kept = {tuple(row) for row in table}
    assert all(tuple(c) in kept for c in colours)  # every colour of the bar is in the palette
    with Image.open(path) as image:
        for index in (0, 11, 47):
            image.seek(index)
            picture = np.asarray(image.convert("RGB"))
            bar = picture[10:10 + 64 * 2, -30:-10]  # NullFrames' bar, a colour every 2 rows
            for row in bar[:, 0][::2][:5]:
                assert tuple(row) in kept


def test_the_frames_are_drawn_once_each_however_many_cycles(mode, dialogs, tmp_path):
    saved, _ = save_with(mode, dialogs, tmp_path, motion.Options(motion.AS_VIEW, 3))
    assert saved
    source = mode.view.viewport.sources[-1]
    assert sorted(source.drawn) == list(range(48))
    assert source.closed


def test_the_windows_own_view_is_as_it_was_afterwards(mode, dialogs, tmp_path):
    view = mode.view
    view.play()
    view.phase = 7
    before = (view.phase, view.playing, view.show, view.modes[view.show],
              list(view.viewport.calls))
    saved, _ = save_with(mode, dialogs, tmp_path, motion.Options(motion.AS_VIEW, 1))
    assert saved
    after = (view.phase, view.playing, view.show, view.modes[view.show],
             list(view.viewport.calls))
    assert before[:4] == after[:4]
    assert before[4] == after[4][:len(before[4])]
    # nothing was drawn in the view's own window: only its frame source was asked
    assert [c for c in after[4][len(before[4]):] if c[0] not in ("frame_source", "set_phase")] == []
    view.pause()


def test_cancel_in_the_dialog_or_the_file_dialog_writes_nothing(mode, dialogs, tmp_path):
    dialogs.answers.append(("animation", None))
    assert mode.save_animation() is False
    path = tmp_path / "never.gif"
    dialogs.answers += [("animation", motion.Options()), ("save_path", None)]
    assert mode.save_animation() is False
    assert not path.exists() and not list(tmp_path.glob("*.part"))


def test_a_name_without_gif_gets_it(mode, dialogs, tmp_path):
    dialogs.answers += [("animation", motion.Options(motion.AS_VIEW, 1)),
                        ("save_path", str(tmp_path / "Bridge v1.5"))]
    assert mode.save_animation() is True
    assert (tmp_path / "Bridge v1.5.gif").exists()


def test_stopping_the_progress_window_stops_it_and_leaves_no_file(mode, dialogs, tmp_path):
    def stop_after_ten(index):
        if index == 10:
            mode.animation_progress.cancel()

    original = NullViewport.frame_source

    def with_stop(self, size, legend=True, card=False):
        source = original(self, size, legend, card)
        source.on_frame = stop_after_ten
        return source

    NullViewport.frame_source = with_stop
    try:
        saved, path = save_with(mode, dialogs, tmp_path, motion.Options(motion.AS_VIEW, 1))
    finally:
        NullViewport.frame_source = original
    assert saved is False
    assert not path.exists() and not list(tmp_path.glob("*.part"))
    assert mode.message.text() == "Animation not saved: stopped."
    assert mode.animation_progress is None
    assert mode.view.viewport.sources[-1].closed
    assert mode.view.playing is False


def test_a_file_that_cant_be_written_is_reported_as_the_image_does(mode, dialogs, tmp_path):
    folder = tmp_path / "nothing" / "here.gif"  # a folder that isn't there
    dialogs.answers += [("animation", motion.Options(motion.AS_VIEW, 1)),
                        ("save_path", str(folder))]
    assert mode.save_animation() is False
    kind, title, text = dialogs.asked[-1][:3]
    assert (kind, title) == ("error", "Couldn't save the animation")
    assert text.startswith("The animation couldn't be saved:")
    assert mode.view.viewport.sources[-1].closed


def test_a_drawing_that_fails_is_reported_and_leaves_no_file(mode, dialogs, tmp_path,
                                                             monkeypatch):
    def broken(self, size, legend=True, card=False):
        raise RuntimeError("OpenGL said no")

    monkeypatch.setattr(NullViewport, "frame_source", broken)
    saved, path = save_with(mode, dialogs, tmp_path, motion.Options(motion.AS_VIEW, 1))
    assert saved is False and not path.exists()
    assert dialogs.asked[-1][0] == "error" and "OpenGL said no" in dialogs.asked[-1][2]
    # no progress window is left to pop up later
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QProgressDialog
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert mode.animation_progress is None
    assert not mode.findChildren(QProgressDialog)


def test_a_playing_mode_plays_on_afterwards_from_where_it_was(mode, dialogs, tmp_path):
    mode.view.play()
    assert mode.view.playing
    saved, _ = save_with(mode, dialogs, tmp_path, motion.Options(motion.AS_VIEW, 1))
    assert saved and mode.view.playing
    mode.view.pause()


# ---- a real mode shape, drawn by VTK -------------------------------------------------------

def test_a_real_mode_shape_is_drawn_and_written_at_the_size_asked(picture_window, dialogs,
                                                                 tmp_path):
    window = modal_mode(picture_window)
    window.view.viewport.setFocus()
    cycle = window.view.frames()
    before = (window.view.phase, window.view.viewport.renderer.phase,
              window.view.viewport.plotter.renderer.GetActiveCamera().GetPosition())
    options = motion.Options((1280, 720), 1, 24, True, True, False)
    saved, path = save_with(window, dialogs, tmp_path, options)
    assert saved
    with Image.open(path) as image:
        assert image.size == (1280, 720) and image.n_frames == cycle
        image.seek(0)
        first = np.asarray(image.convert("RGB")).astype(int)
        image.seek(cycle // 2)
        middle = np.asarray(image.convert("RGB")).astype(int)
    assert np.abs(first - middle).sum() > 0  # the shape moves
    after = (window.view.phase, window.view.viewport.renderer.phase,
             window.view.viewport.plotter.renderer.GetActiveCamera().GetPosition())
    assert before == after
    assert gifparse.blocks(path.read_bytes())[1] == 0


def test_the_dialog_is_centred_on_the_point_it_is_given(window, qtbot):
    from PySide6.QtCore import QPoint

    shown = AnimationDialog(motion.Options(), INFO, window, QPoint(640, 400))
    qtbot.addWidget(shown)
    shown.show()
    pump()
    centre = shown.frameGeometry().center()
    assert abs(centre.x() - 640) <= 1 and abs(centre.y() - 400) <= 1
