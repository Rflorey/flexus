"""PDF pages and image files as text and as pictures small enough to send.

A picture is a PNG, or a JPEG where that is under half the size, of at most LONG_EDGE pixels
on its longer side. Every one is encoded again from its pixels, so no EXIF or other metadata,
such as where a photo was taken, goes with it. A region [left, top, right, bottom], fractions
from 0 to 1, takes that part alone, at full detail. pypdfium2 and Pillow are imported when
used.
"""

from __future__ import annotations

import io
import warnings
from contextlib import contextmanager
from pathlib import Path

from .files import ReadError, check_size, missing_library

__all__ = ["IMAGE_SUFFIXES", "LONG_EDGE", "image_size", "read_image", "pdf_page_count",
           "pdf_render", "pdf_text"]

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp")
LONG_EDGE = 1568
#: The most a PDF page is magnified, so that a tiny region doesn't become a huge picture.
_MOST_SCALE = 50.0


def _pillow():
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise missing_library("images", "Pillow") from None
    return Image, ImageOps


def _encoded(image):
    """(media type, bytes) of the Pillow ``image``, which holds pixels alone."""
    Image, _ = _pillow()
    if image.mode not in ("RGB", "L"):
        if image.mode == "P" or "A" in image.mode or "transparency" in image.info:
            image = image.convert("RGBA")
            paper = Image.new("RGB", image.size, "white")
            paper.paste(image, mask=image.getchannel("A"))
            image = paper
        else:
            image = image.convert("RGB")
    image.thumbnail((LONG_EDGE, LONG_EDGE), Image.Resampling.LANCZOS)
    image.info.clear()  # EXIF, comments and colour profiles, which saving would copy
    png, jpeg = io.BytesIO(), io.BytesIO()
    image.save(png, "PNG")
    image.save(jpeg, "JPEG", quality=85)
    if jpeg.tell() < png.tell() / 2:
        return "image/jpeg", jpeg.getvalue()
    return "image/png", png.getvalue()


@contextmanager
def _opened(path):
    check_size(path)
    Image, ImageOps = _pillow()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Image.open(path) as image:
                yield image, ImageOps
    except (ReadError, FileNotFoundError, PermissionError):
        raise
    except Exception:  # not an image, damaged, or too large for Pillow to open
        raise ReadError(f"{Path(path).name} couldn't be read as an image. It may be damaged "
                        "or too large.") from None


def image_size(path):
    """(width, height) in pixels of the image at ``path``, as it is shown."""
    with _opened(path) as (image, _):
        width, height = image.size
        if image.getexif().get(0x0112, 1) >= 5:  # turned on its side
            width, height = height, width
        return width, height


def read_image(path, region=None):
    """(media type, bytes) of the image at ``path``, or of the ``region`` of it."""
    with _opened(path) as (image, ImageOps):
        picture = ImageOps.exif_transpose(image)
        if region is not None:
            left, top, right, bottom = region
            width, height = picture.size
            x, y = int(left * width), int(top * height)
            picture = picture.crop((x, y, max(x + 1, round(right * width)),
                                    max(y + 1, round(bottom * height))))
        return _encoded(picture.copy())


@contextmanager
def _pdf(path):
    check_size(path)
    try:
        import pypdfium2
    except ImportError:
        raise missing_library("PDF files", "pypdfium2") from None
    name = Path(path).name
    try:
        document = pypdfium2.PdfDocument(Path(path).read_bytes())
    except pypdfium2.PdfiumError as exc:
        if "password" in str(exc).lower():
            raise ReadError(f"{name} is protected with a password, so it can't be read. Ask "
                            "the user for a copy without one.") from None
        raise ReadError(f"{name} couldn't be read as a PDF.") from None
    try:
        yield document
    except pypdfium2.PdfiumError:
        raise ReadError(f"A page of {name} couldn't be read.") from None
    finally:
        document.close()


def pdf_page_count(path):
    with _pdf(path) as document:
        return len(document)


def pdf_text(path, pages):
    """The text of each of ``pages`` (numbered from 1) of the PDF at ``path``."""
    with _pdf(path) as document:
        texts = []
        for number in pages:
            text = document[number - 1].get_textpage().get_text_bounded()
            texts.append(text.replace("\r\n", "\n"))
        return texts


def pdf_render(path, pages, region=None):
    """(media type, bytes) of each of ``pages`` of the PDF, or of the ``region`` of each."""
    _pillow()
    left, top, right, bottom = region or (0.0, 0.0, 1.0, 1.0)
    with _pdf(path) as document:
        pictures = []
        for number in pages:
            page = document[number - 1]
            width, height = page.get_size()
            longer = max((right - left) * width, (bottom - top) * height, 1e-3)
            bitmap = page.render(scale=min(LONG_EDGE / longer, _MOST_SCALE),
                                 crop=(left * width, (1 - bottom) * height,
                                       (1 - right) * width, top * height))
            pictures.append(_encoded(bitmap.to_pil().copy()))
        return pictures
