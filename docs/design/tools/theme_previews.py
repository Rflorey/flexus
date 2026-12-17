"""Make the pictures that the theme cards of Settings ▸ Appearance show, one of each look's
3D view: the design's own renders, fea-<look>.png, which flexus_renders.py draws (its scene
fea) and the mockups show, cut down to a fifth of their size, 360 by 220 px, enough for a
card on a screen at 300 %, as PNG, which Qt reads without a plugin.

Usage, from the repository, with Pillow (it comes with matplotlib):

    python docs/design/tools/theme_previews.py --renders DIR [--out DIR]

It writes src/flexus/gui/themes/previews/<look>.png unless --out names another folder. It
refuses a render that isn't 1800 by 1100 px, and prints each render's SHA-256 beside that of
the one the pictures in the repository were made from, so that a changed render is noticed.
A given Pillow makes the same files from the same renders.
"""
import argparse
import hashlib
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parents[2] / "src" / "flexus" / "gui" / "themes" / "previews"
LOOKS = ("daylight", "drafting", "graphite", "midnight")
#: The renders' size, and the pictures', in px.
RENDER, PICTURE = (1800, 1100), (360, 220)
#: The SHA-256 of the renders that the pictures in the repository were made from.
MADE_FROM = {
    "daylight": "b615a1eb0c964466246e555cc9a55ab993795ec5bc26e714979c8364361f4109",
    "drafting": "5248652799b9f69f9a77fed7dbbf82ada57e6d484e29a6e9ac658fe745db3022",
    "graphite": "064cedccd5330b84336a433c7a8175998f0b83d2ef9afc424b5081a1ff6c9934",
    "midnight": "949a1377f13d02e34835bd517a94f559e89daebe5fcc4d48e8ccc6fed6129a36",
}


def make(renders, out):
    """Write each look's picture from its render in ``renders`` to ``out``. Returns, by
    look, the render's SHA-256."""
    from PIL import Image

    out.mkdir(parents=True, exist_ok=True)
    digests = {}
    for look in LOOKS:
        path = renders / f"fea-{look}.png"
        digests[look] = hashlib.sha256(path.read_bytes()).hexdigest()
        with Image.open(path) as render:
            if render.size != RENDER:
                raise SystemExit(f"{path} is {render.size[0]} by {render.size[1]} px, not "
                                 f"{RENDER[0]} by {RENDER[1]}: is it the design's render?")
            picture = render.convert("RGB").resize(PICTURE, Image.Resampling.LANCZOS)
        picture.save(out / f"{look}.png", "PNG", optimize=True)
    return digests


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--renders", type=pathlib.Path, required=True,
                        help="the folder of flexus_renders.py's pictures, fea-<look>.png")
    parser.add_argument("--out", type=pathlib.Path, default=OUT)
    args = parser.parse_args(argv)
    for look, digest in make(args.renders, args.out).items():
        same = "the same as" if digest == MADE_FROM[look] else "NOT the same as"
        print(f"{look}: render {digest}, {same} the one the pictures were made from")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
