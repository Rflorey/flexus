"""A GIF file's blocks, read, for the tests: how many frames it has and how many of them bring a
colour table of their own, which a GIF with one palette for all its frames has none of."""


def blocks(raw):
    """(the frames, how many have a local colour table) of a GIF's bytes."""
    flags = raw[10]
    pos = 13 + (3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0)
    frames, local = 0, 0
    while raw[pos] != 0x3B:
        kind = raw[pos]
        if kind == 0x21:  # an extension: its sub-blocks
            pos += 2
            while raw[pos]:
                pos += raw[pos] + 1
            pos += 1
        elif kind == 0x2C:  # an image
            packed = raw[pos + 9]
            frames += 1
            pos += 10
            if packed & 0x80:
                local += 1
                pos += 3 * 2 ** ((packed & 7) + 1)
            pos += 1
            while raw[pos]:
                pos += raw[pos] + 1
            pos += 1
        else:
            raise ValueError(f"a block of kind {kind:#x} in a GIF")
    return frames, local


def global_palette(raw):
    """The file's global colour table, as 3 bytes a colour, or None."""
    flags = raw[10]
    if not flags & 0x80:
        return None
    return raw[13:13 + 3 * 2 ** ((flags & 7) + 1)]
