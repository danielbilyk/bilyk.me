"""Wishlist pictures come in every shape. Each becomes a square. Needs Pillow."""
import io

from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 30_000_000  # Pillow refuses twice that.


class NotAPicture(Exception):
    pass


def decode(data):
    try:
        picture = Image.open(io.BytesIO(data))
        picture.draft('RGB', (1280, 1280))  # A large JPEG opens at a fraction of its size, and of the time.
        picture = ImageOps.exif_transpose(picture)
        if 'A' in picture.getbands() or 'transparency' in picture.info:
            picture = Image.alpha_composite(Image.new('RGBA', picture.size, 'white'), picture.convert('RGBA'))
        return picture.convert('RGB')
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise NotAPicture('is not a picture I can open') from None


def framing(picture):
    """Decide what the square shows, the way a person would: products whole, photographs cropped."""
    width, height = picture.size
    small = picture.resize((64, 64))
    edge = [small.getpixel((x, y)) for x in range(64) for y in range(64) if x in (0, 63) or y in (0, 63)]
    white = sum(min(pixel) > 238 for pixel in edge) / len(edge)
    black = sum(max(pixel) < 24 for pixel in edge) / len(edge)
    ratio = width / height
    if .9 <= ratio <= 1.12:
        return {}
    if black > .85:
        return {'mat': ['black', 0]}
    if white > .85:
        return {'mat': ['white', .05]}
    # Covers and boxes carry a title at the top, so tall pictures stay whole.
    return {'mat': ['white', .09]} if ratio < 1 else {}


def square(picture, size, crop=None, mat=None):
    """Cut from the middle, from crop [left, top, side], or shown whole on a mat [colour, margin as a share of the side]."""
    if crop:
        left, top, side = crop
        picture = picture.crop((left, top, left + side, top + side))
    if mat:
        colour, margin = mat
        if colour == 'white':  # Studio white is rarely quite white: lift it, or its edge shows on the mat.
            picture = picture.point([min(255, round(value * 255 / 244)) for value in range(256)] * 3)
        inside = round(size * (1 - 2 * margin))
        picture = ImageOps.pad(ImageOps.contain(picture, (inside, inside)), (inside, inside), color=colour)
        picture = ImageOps.expand(picture, (size - inside) // 2, colour)
    return ImageOps.fit(picture, (size, size), Image.Resampling.LANCZOS)
