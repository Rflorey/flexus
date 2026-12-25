"""What an animation needs worked out before a picture is drawn (flexus.app.animation): the
options and their limits, which frames make the animation, how long a GIF shows each, how
large it is and what the dialog says of it. They need only NumPy and SciPy, so they run in
the core-only CI job too."""

import pytest

from flexus.app import animation as motion


def test_the_options_start_as_the_dialog_does():
    options = motion.Options()
    assert (options.size, options.cycles, options.rate, options.loop, options.legend,
            options.card) == (motion.AS_VIEW, 2, 24, True, True, False)


def test_the_options_are_held_to_their_limits():
    assert motion.Options(cycles=0).clamped().cycles == 1
    assert motion.Options(cycles=99).clamped().cycles == 10
    assert motion.Options(cycles=5).clamped().cycles == 5
    assert motion.Options(rate=17).clamped().rate == 24
    assert [r for r in motion.RATES if motion.Options(rate=r).clamped().rate == r] == [24, 12, 30]
    kept = motion.Options((1280, 720), 3, 12, False, False, True).clamped()
    assert (kept.size, kept.cycles, kept.rate, kept.loop, kept.legend, kept.card) == (
        (1280, 720), 3, 12, False, False, True)


def test_the_length_is_the_cycles_frames_that_many_times_and_the_indexes_go_round():
    assert motion.length(48, 2) == 96
    assert motion.length(24, 1) == 24
    indexes = motion.frame_indexes(4, 3)
    assert indexes == [0, 1, 2, 3] * 3
    assert motion.frame_indexes(48, 1) == list(range(48))
    assert len(motion.frame_indexes(48, 10)) == 480


def test_a_gif_counts_in_hundredths_so_24_frames_a_second_is_40_ms():
    assert [motion.delay_cs(r) for r in (24, 12, 30)] == [4, 8, 3]
    assert [motion.delay_ms(r) for r in (24, 12, 30)] == [40, 80, 30]
    assert motion.delay_cs(100) == 2 and motion.delay_cs(1000) == 2  # no faster than browsers play


def test_the_pictures_size_is_the_views_or_the_one_chosen():
    assert motion.pixel_size(motion.AS_VIEW, (1180, 596)) == (1180, 596)
    assert motion.pixel_size((1280, 720), (1180, 596)) == (1280, 720)
    assert motion.size_words(motion.AS_VIEW, (1180, 596)) == "As the 3D view (1180 × 596)"
    assert motion.size_words((1920, 1080)) == "1920 × 1080"
    assert motion.SIZES == ((1280, 720), (1920, 1080))


def test_the_dialog_words_for_the_frames_and_the_size_of_the_file():
    assert motion.frames_text(48) == "48 frames" and motion.frames_text(1) == "1 frame"
    assert motion.size_text(1_400_000) == "About 1.4 MB"
    assert motion.size_text(640_000) == "About 640 KB"
    assert motion.size_text(3) == "About 10 KB"


@pytest.mark.parametrize("size", [(640, 360), (1180, 596), (1920, 1080)])
def test_the_estimate_grows_with_frames_and_with_pixels_but_slower_than_pixels(size):
    one = motion.estimate_bytes(*size, 1)
    assert motion.estimate_bytes(*size, 48) == pytest.approx(48 * one, rel=0.01)
    bigger = motion.estimate_bytes(size[0] * 2, size[1] * 2, 1)
    assert one < bigger < 4 * one


def test_the_estimate_is_what_measured_gifs_of_the_footbridge_came_to():
    """48 frames of the first mode took 2.60 MB at 834 by 340 and 10.59 MB at 1920 by 1080."""
    assert motion.estimate_bytes(834, 340, 48) == pytest.approx(2_600_000, rel=0.2)
    assert motion.estimate_bytes(1920, 1080, 48) == pytest.approx(10_590_000, rel=0.2)
