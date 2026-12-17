"""Read what the tests need from a TrueType font, with the standard library only: the code
points it has glyphs for, its family name and its weights."""
import struct


def tables(data):
    """The font's tables, by tag."""
    count = struct.unpack(">H", data[4:6])[0]
    out = {}
    for i in range(count):
        tag, _, offset, length = struct.unpack(">4sIII", data[12 + 16 * i: 28 + 16 * i])
        out[tag.decode("latin-1")] = data[offset:offset + length]
    return out


def codepoints(data):
    """Every code point the font maps to a glyph, from its fullest Unicode cmap subtable."""
    cmap = tables(data)["cmap"]
    count = struct.unpack(">H", cmap[2:4])[0]
    subtables = {}
    for i in range(count):
        platform, encoding, offset = struct.unpack(">HHI", cmap[4 + 8 * i: 12 + 8 * i])
        subtables[(platform, encoding)] = offset
    offset = next((subtables[k] for k in ((3, 10), (0, 4), (0, 6), (3, 1), (0, 3))
                   if k in subtables), None)
    if offset is None:
        raise ValueError("the font has no Unicode cmap")
    fmt = struct.unpack(">H", cmap[offset:offset + 2])[0]
    found = set()
    if fmt == 4:
        segx2 = struct.unpack(">H", cmap[offset + 6:offset + 8])[0]
        segs = segx2 // 2
        ends = struct.unpack(f">{segs}H", cmap[offset + 14:offset + 14 + segx2])
        starts = struct.unpack(f">{segs}H", cmap[offset + 16 + segx2:offset + 16 + 2 * segx2])
        deltas = struct.unpack(f">{segs}h", cmap[offset + 16 + 2 * segx2:offset + 16 + 3 * segx2])
        at = offset + 16 + 3 * segx2
        range_offsets = struct.unpack(f">{segs}H", cmap[at:at + segx2])
        for i in range(segs):
            for c in range(starts[i], ends[i] + 1):
                if c == 0xFFFF:
                    continue
                if range_offsets[i] == 0:
                    glyph = (c + deltas[i]) & 0xFFFF
                else:
                    pos = at + 2 * i + range_offsets[i] + 2 * (c - starts[i])
                    glyph = struct.unpack(">H", cmap[pos:pos + 2])[0]
                    glyph = (glyph + deltas[i]) & 0xFFFF if glyph else 0
                if glyph:
                    found.add(c)
    elif fmt == 12:
        groups = struct.unpack(">I", cmap[offset + 12:offset + 16])[0]
        for i in range(groups):
            first, last, _ = struct.unpack(">III", cmap[offset + 16 + 12 * i:offset + 28 + 12 * i])
            found.update(range(first, last + 1))
    else:
        raise ValueError(f"cmap format {fmt} isn't read here")
    return found


def family(data):
    """The typographic family name (name ID 16), or the legacy one (ID 1) if there is none."""
    names = tables(data)["name"]
    count, start = struct.unpack(">HH", names[2:6])
    found = {}
    for i in range(count):
        platform, _, language, name_id, length, offset = struct.unpack(
            ">HHHHHH", names[6 + 12 * i: 18 + 12 * i])
        if platform == 3 and language == 0x409 and name_id in (1, 16):
            found[name_id] = names[start + offset:start + offset + length].decode("utf-16-be")
    return found.get(16) or found[1]


def weights(data):
    """(weight,) for a static font; (lightest, heaviest) for a variable one's wght axis."""
    t = tables(data)
    if "fvar" in t:
        fvar = t["fvar"]
        axes_at, _, count, size = struct.unpack(">HHHH", fvar[4:12])
        for i in range(count):
            at = axes_at + i * size
            tag, low, _, high = struct.unpack(">4siii", fvar[at:at + 16])
            if tag == b"wght":
                return (round(low / 65536), round(high / 65536))
    return (struct.unpack(">H", t["OS/2"][4:6])[0],)
