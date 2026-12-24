"""Draw the mockups as pictures, with headless Microsoft Edge: no window, a throwaway profile.

Each screen is filled in for one look by resolve.js (Node), saved as a plain page whose 3D
pictures point at the renders that flexus_renders.py makes, and photographed at 2x, or at
the scale --scale gives, as 1.25 for a screen at 125 %.
The pictures in ../reference were made this way, then brought back to the board's own
size, 1x, and saved as WebP (--webp).

Usage:
  python flexus_renders.py                    # in a scratch folder: the 12 3D pictures
  python render_mockups.py --renders DIR --out OUT [--webp] [--scale 2] [Screen-look ...]
Screens: Main (FEA), Dynamics, Multibody, Settings, Units, Dimensions; looks: daylight, drafting, graphite,
midnight. With none named, it draws all 16.
"""
import argparse
import pathlib
import re
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
MOCKUPS = HERE.parent / "mockups"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
LOOKS = ("daylight", "drafting", "graphite", "midnight")
SCREENS = {"Main": "fea", "Dynamics": "dynamics", "Multibody": "multibody",
           "Settings": "settings", "Units": "units", "Dimensions": "dimensions"}
SIZES = {"Settings": (960, 640), "Units": (960, 640)}  # the dialog is a fixed board; the screens are 1440 x 900 pages
# The mockups name their 3D pictures by the design page's upload ids.
BLOBS = {
    "a2a1d3d7c5f2078fa3e5429d4dae4284": "fea-daylight",
    "3926175a7f89dbbf92a3ef9b5e97f22c": "fea-drafting",
    "ddaf4c1cff586ea2c9c0781a9ecbe74c": "fea-graphite",
    "ddcb35fb2d626847b16a7463a8fc7b7f": "fea-midnight",
    "109ab6a927a20c0b118df29214eaf64e": "dyn-daylight",
    "1de2f29b4cca04209e47b0861b560e19": "dyn-drafting",
    "35fda7e3cfe2f8325e02730eac63fb3a": "dyn-graphite",
    "d45f8ada5b6d4fff9a4bf3562c9ecb0d": "dyn-midnight",
    "867582a235a5061c5c96998cfcab0180": "mbd-daylight",
    "f87cc0617b520bd2623776277b81fc16": "mbd-drafting",
    "73495db6f73bbb7f84012545817bdf4f": "mbd-graphite",
    "df453863df87a8a15a54af7ac538334d": "mbd-midnight",
    "ca05b3b26c1e532e3927f8ef8cd0b8d4": "dim-daylight",
    "981a3497a8a2d85f0efd2652b7cb5c07": "dim-drafting",
    "265f42fa6d095bd1ce2b04707915ded2": "dim-graphite",
    "dd1c42721315c2a42b44c88f9bd3ad72": "dim-midnight",
}


def page(screen, look, renders, work):
    out = work / screen
    subprocess.run(["node", str(HERE / "resolve.js"), str(MOCKUPS / f"{screen}.dc.html"),
                    str(out)], check=True, capture_output=True, text=True)
    body = (out / f"{look}.html").read_text(encoding="utf-8")
    body = body.replace("<x-dc>", "<div>").replace("</x-dc>", "</div>")
    body = body.replace("<helmet>", "<div>").replace("</helmet>", "</div>")
    body = re.sub(r"/_blob/([0-9a-f]{32})",
                  lambda m: (renders / f"{BLOBS[m.group(1)]}.png").as_uri(), body)
    html = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            f"<title>{screen} {look}</title><style>html,body{{margin:0;background:#888}}"
            f"</style></head><body>{body}</body></html>")
    f = work / f"{screen}-{look}.html"
    f.write_text(html, encoding="utf-8")
    return f


def shoot(html, png, profile, size, scale=2.0):
    cmd = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
           "--no-default-browser-check", "--disable-extensions", f"--user-data-dir={profile}",
           f"--window-size={size[0]},{size[1]}", f"--force-device-scale-factor={scale:g}",
           "--virtual-time-budget=10000", f"--screenshot={png}", html.as_uri()]
    subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=True)


def webp(png, scale):
    """Save ``png``, photographed at ``scale``, as WebP at the board's own size, 1x, as the
    pictures in ../reference are: halved from 2x, or brought down from 1.25. Returns the
    WebP's path."""
    from PIL import Image

    with Image.open(png) as shot:
        im = shot.convert("RGB")
    out = png.with_suffix(".webp")
    im.resize((round(im.width / scale), round(im.height / scale)), Image.LANCZOS).save(
        out, "WEBP", quality=90, method=6)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--renders", type=pathlib.Path, required=True,
                    help="the folder of 3D pictures from flexus_renders.py")
    ap.add_argument("--out", type=pathlib.Path, required=True)
    ap.add_argument("--webp", action="store_true",
                    help="also write WebP at 1x, as in ../reference")
    ap.add_argument("--scale", type=float, default=2.0,
                    help="the device scale to draw at: 2, or 1.25 for references at 125 %%")
    ap.add_argument("jobs", nargs="*")
    args = ap.parse_args()
    jobs = args.jobs or [f"{s}-{look}" for s in SCREENS for look in LOOKS]
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work, profile = pathlib.Path(tmp) / "pages", pathlib.Path(tmp) / "edge"
        work.mkdir()
        for job in jobs:
            screen, look = job.split("-")
            png = args.out / f"{SCREENS[screen]}-{look}.png"
            shoot(page(screen, look, args.renders, work), png, profile,
                  SIZES.get(screen, (1440, 900)), args.scale)
            if args.webp:
                webp(png, args.scale)
            print(png.name)


if __name__ == "__main__":
    main()
