"""What an animation of the 3D view needs worked out before a picture is drawn, for any front
end: the options the Save animation dialog offers and keeps, which frames of the shape's
sequence make the animation and how long each is shown, how large it is, and what the dialog
says of it. Nothing here draws or writes a file: the window draws the frames and a GIF writer
(flexus.gui.qt.gifwriter) puts them in a file.

A mode shape plays as a cycle: its sequence's frames, once through, then again (views.PERIOD).
An animation of ``cycles`` cycles is those frames, one cycle after another. ``length`` is the
one place that says how many frames that makes, so that a study that steps through its results
once could say its own later.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["AS_VIEW", "BYTES", "CYCLES", "DEFAULT_CYCLES", "DEFAULT_RATE", "EXTRA", "Options",
           "MAX_PIXELS", "RATES", "SIZES", "delay_cs", "delay_ms", "estimate_bytes",
           "frame_indexes",
           "frames_text", "length", "memory_gb", "pixel_size", "size_text", "size_words",
           "too_large", "too_large_text"]

#: How many cycles an animation may be, the one it starts as, and the frame rates offered,
#: in frames a second, the one it starts as. It starts as one cycle: an animation that loops
#: plays it over and over, so a second would only make the file twice as large.
CYCLES = (1, 10)
DEFAULT_CYCLES = 1
RATES = (24, 12, 30)
DEFAULT_RATE = 24
#: The sizes offered besides the 3D view's own, in pixels.
SIZES = ((1280, 720), (1920, 1080))
#: The size the dialog starts with.
AS_VIEW = "view"
#: How a GIF counts time: in hundredths of a second, which browsers play no faster than 2 of
#: (a delay of 0 or 1 is taken as 10).
LEAST_CS = 2
#: A GIF frame of a rendered shape takes about BYTES * pixels ** EXPONENT bytes once compressed
#: (a frame of a larger picture is mostly plain ground, so it grows more slowly than its
#: pixels): measured on the footbridge's first mode, drawn 640 by 360 to 1920 by 1080, with
#: the colour legend and without it, written by gui.qt.gifwriter, which came to 3.7 to 5.0 for
#: BYTES at 0.742 (4.5 and 4.9 for the whole 48 frames at 1920 by 1080 and 834 by 340).
BYTES, EXPONENT = 4.6, 0.74
#: The most pixels, all the frames together, one animation may have: the writer keeps every
#: frame, a byte a pixel, until the file is written (Pillow copies each), so this is about
#: 0.5 GB of frames in memory.
MAX_PIXELS = 500_000_000
#: The words the extra is given in the dialog ("a GIF, which plays in browsers...").
EXTRA = "Saved as a GIF, which plays in browsers, Word and PowerPoint."


@dataclass
class Options:
    """What the dialog asks, and keeps for the session. ``size`` is AS_VIEW or one of SIZES,
    ``cycles`` how many times the shape goes through its cycle, ``rate`` frames a second,
    ``loop`` whether it plays over and over (else once), ``legend`` and ``card`` whether the
    colour legend and the study card are drawn into the pictures."""

    size: object = AS_VIEW
    cycles: int = DEFAULT_CYCLES
    rate: int = DEFAULT_RATE
    loop: bool = True
    legend: bool = True
    card: bool = False

    def clamped(self):
        """These options with ``cycles`` within CYCLES and ``rate`` one of RATES."""
        cycles = min(max(int(self.cycles), CYCLES[0]), CYCLES[1])
        rate = self.rate if self.rate in RATES else DEFAULT_RATE
        return Options(self.size, cycles, rate, self.loop, self.legend, self.card)


def length(cycle, cycles):
    """How many frames an animation of ``cycles`` cycles of a shape whose cycle has ``cycle``
    frames is: the rule that fixes the length, in one place."""
    return int(cycle) * int(cycles)


def frame_indexes(cycle, cycles):
    """Which frame of the shape's sequence each frame of the animation shows, in order: the
    cycle's frames, ``cycles`` times over."""
    return [i % cycle for i in range(length(cycle, cycles))]


def delay_cs(rate):
    """How long a GIF shows each frame at ``rate`` frames a second, in hundredths of a
    second, which is how a GIF counts: 100 / rate, rounded, and at least LEAST_CS. 24 frames
    a second is 4 (40 ms, a true 25), 12 is 8 (80 ms) and 30 is 3 (30 ms, a true 33)."""
    return max(LEAST_CS, round(100 / rate))


def delay_ms(rate):
    """The time a GIF frame is shown at ``rate`` frames a second, in ms (delay_cs * 10)."""
    return 10 * delay_cs(rate)


def pixel_size(size, view):
    """The (width, height) in pixels of ``size``, AS_VIEW or one of SIZES, where the 3D view
    is ``view`` = (width, height) pixels."""
    return tuple(view) if size == AS_VIEW else tuple(size)


def size_words(size, view=None):
    """The dialog's words for ``size``: "As the 3D view (1180 × 596)", "1280 × 720"."""
    if size == AS_VIEW:
        return f"As the 3D view ({view[0]} × {view[1]})"
    return f"{size[0]} × {size[1]}"


def frames_text(count):
    """"48 frames", or "1 frame"."""
    return f"{count} frame" + ("" if count == 1 else "s")


def estimate_bytes(width, height, frames):
    """About how large the GIF is, in bytes, before it is made: each frame BYTES times its
    pixels to the power EXPONENT, as measured (see BYTES), times the number of frames."""
    return int(frames * BYTES * (width * height) ** EXPONENT)


def size_text(size):
    """How the dialog says ``size`` bytes: "About 1.4 MB", "About 640 KB", to two figures."""
    if size >= 1_000_000:
        return f"About {size / 1_000_000:.1f} MB"
    return f"About {max(round(size / 10_000) * 10, 10)} KB"


def too_large(width, height, frames):
    """Whether an animation of ``frames`` frames of ``width`` by ``height`` px is more than
    MAX_PIXELS pixels, which is more than it may be."""
    return frames * width * height > MAX_PIXELS


def memory_gb(width, height, frames):
    """About how many GB the frames take in memory while the file is written: a byte a pixel."""
    return frames * width * height / 1e9


def too_large_text(width, height, frames):
    """What the dialog says in place of the estimate when the choices are too large."""
    return (f"Too large to save: about {memory_gb(width, height, frames):.1f} GB of frames in "
            "memory. Choose fewer cycles or a smaller size.")
