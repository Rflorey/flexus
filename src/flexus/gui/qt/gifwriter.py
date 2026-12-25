"""Writing an animation as a GIF file, with Pillow.

``write_gif`` is given the frames to show, as indexes into a shape's sequence, and a function
that draws one, and writes the file: one palette of 256 colours for all the frames, so that a
colour doesn't change from one frame to the next, and a global colour table alone, with none
of the frames' own. A frame the animation shows more than once, as a cycle goes round again,
is drawn once.

The palette keeps the colour bar's colours exact (``exact``, the colours of the bar as RGB
rows): up to EXACT of them, spaced evenly where the bar has more, and the rest of its 256
colours are a median cut of a sample of the frames, which has the background, the greys and
the blends of the lines' edges. A frame's pixels take the nearest of them, with no dither,
which would crawl from frame to frame.

A GIF counts a frame's time in hundredths of a second (flexus.app.animation.delay_cs). It
loops forever where ``loop`` is true, and plays once where it isn't. The file is written
beside its place and moved there when whole, so that a stop or a failure leaves nothing.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
from PIL import Image

__all__ = ["EXACT", "SAMPLE", "Cancelled", "make_palette", "write_gif"]

#: How many of the colour bar's colours the palette keeps exact, at most, and how many frames
#: the rest of its colours are worked out from.
EXACT, SAMPLE = 192, 8
#: The sample is looked at every STRIDE'th pixel along and down, as a median cut of all of
#: them would take long and weigh no more.
STRIDE = 2


class Cancelled(Exception):
    """The person stopped the animation being made."""


def _evenly(rows, most):
    """``rows``, or ``most`` of them spaced evenly, the first and last among them."""
    if len(rows) <= most:
        return rows
    return rows[np.unique(np.linspace(0, len(rows) - 1, most).round().astype(int))]


def make_palette(samples, exact=None):
    """A 256-colour palette for ``samples``, frames as height by width by 3 arrays of bytes,
    with the colours of ``exact``, RGB rows, kept as they are: 768 bytes, R G B for each of
    the 256 colours, the exact ones first."""
    kept = np.empty((0, 3), dtype=np.uint8)
    if exact is not None and len(exact):
        rows = np.asarray(exact, dtype=np.uint8).reshape(-1, 3)
        _, first = np.unique(rows, axis=0, return_index=True)
        kept = _evenly(rows[np.sort(first)], EXACT)
    room = 256 - len(kept)
    sample = np.concatenate([np.asarray(frame)[::STRIDE, ::STRIDE].reshape(-1, 3)
                             for frame in samples])
    picture = Image.fromarray(sample.reshape(1, -1, 3), "RGB")
    cut = picture.quantize(colors=room, method=Image.Quantize.MEDIANCUT,
                           dither=Image.Dither.NONE)
    rest = np.array(cut.getpalette()[: 3 * room], dtype=np.uint8).reshape(-1, 3)
    palette = np.zeros((256, 3), dtype=np.uint8)
    palette[: len(kept)] = kept
    palette[len(kept): len(kept) + len(rest)] = rest
    return palette.tobytes()


def _packed(rows):
    rows = np.asarray(rows, dtype=np.uint32)
    return (rows[..., 0] << 16) | (rows[..., 1] << 8) | rows[..., 2]


class _Mapping:
    """Puts frames on a palette: a pixel that is exactly a colour of the palette takes it, any
    other the nearest, none dithered. (Pillow's own mapping to a palette is by a coarse table
    of colours, which moves even a colour that is in the palette by a few steps.)"""

    def __init__(self, palette):
        self.palette = palette
        self.image = Image.new("P", (1, 1))
        self.image.putpalette(palette)
        rows = np.frombuffer(palette, np.uint8).reshape(256, 3)
        keys, first = np.unique(_packed(rows), return_index=True)
        self.keys, self.index = keys, first.astype(np.uint8)

    def __call__(self, frame):
        frame = np.ascontiguousarray(frame)
        nearest = np.asarray(Image.fromarray(frame, "RGB").quantize(
            palette=self.image, dither=Image.Dither.NONE))
        packed = _packed(frame)
        at = np.minimum(np.searchsorted(self.keys, packed), len(self.keys) - 1)
        indexes = np.where(self.keys[at] == packed, self.index[at], nearest)
        out = Image.fromarray(indexes.astype(np.uint8), "P")
        out.putpalette(self.palette)
        return out


def write_gif(path, indexes, draw, delay_cs, loop=True, exact=None, progress=None):
    """Write the animation that shows frame ``indexes[0]``, then ``indexes[1]``, and so on, of
    what ``draw(index)`` draws (a height by width by 3 array of bytes), each for ``delay_cs``
    hundredths of a second, to the file ``path``. ``exact`` is the colour bar's colours, if
    the frames have one. ``progress(done, total)`` is told as each frame that has to be
    drawn is, then once more as the file is written; it returns False to stop, which raises
    Cancelled. Returns the file's size in bytes."""
    path = Path(path)
    unique = list(dict.fromkeys(indexes))
    total = len(unique) + 1
    if not unique:
        raise ValueError("an animation needs a frame")

    def step(done):
        if progress is not None and progress(done, total) is False:
            raise Cancelled

    step(0)
    drawn = {}
    for at in _evenly(np.arange(len(unique)), SAMPLE):
        drawn[unique[int(at)]] = draw(unique[int(at)])
        step(len(drawn))
    palette = make_palette(list(drawn.values()), exact)
    reference = _Mapping(palette)
    shown, ready = {}, len(drawn)
    for index in unique:
        if index in drawn:
            frame = drawn.pop(index)
        else:
            frame = draw(index)
            ready += 1
            step(ready)
        shown[index] = reference(frame)
        del frame
    frames = [shown[index] for index in indexes]
    part = path.with_name(path.name + ".part")
    options = {"save_all": True, "append_images": frames[1:], "duration": 10 * delay_cs,
               "palette": palette, "optimize": False, "disposal": 1}
    if loop:
        options["loop"] = 0
    try:
        frames[0].save(part, format="GIF", **options)
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)
    if progress is not None:
        progress(total, total)
    return path.stat().st_size
