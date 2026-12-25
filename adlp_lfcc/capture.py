"""Screen capture helpers. Only the primary display is used in this version."""
from __future__ import annotations

from io import BytesIO
from PIL import Image, ImageGrab


def grab_primary_screen() -> Image.Image:
    """Capture the primary Windows desktop, including all visible applications."""
    shot = ImageGrab.grab(all_screens=False)
    if shot.mode != "RGB":
        shot = shot.convert("RGB")
    return shot


def encode_screenshot(image: Image.Image, quality: int = 88) -> tuple[bytes, str, int, int]:
    """Return JPEG bytes, MIME type, width and height."""
    rgb = image.convert("RGB") if image.mode != "RGB" else image
    buffer = BytesIO()
    rgb.save(buffer, format="JPEG", quality=quality, optimize=True)
    return buffer.getvalue(), "image/jpeg", rgb.width, rgb.height


def encode_image_png(image: Image.Image) -> tuple[bytes, str, int, int]:
    """Lossless option for small cropped screenshots."""
    rgb = image.convert("RGB") if image.mode != "RGB" else image
    buffer = BytesIO()
    rgb.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue(), "image/png", rgb.width, rgb.height


def crop_rect(image: Image.Image, start: tuple[int, int], end: tuple[int, int]) -> Image.Image | None:
    """Crop a drag rectangle, accepting either drag direction; tiny drags are ignored."""
    x1, y1 = start
    x2, y2 = end
    left, right = sorted((int(x1), int(x2)))
    top, bottom = sorted((int(y1), int(y2)))
    left = max(0, left)
    top = max(0, top)
    right = min(image.width, right)
    bottom = min(image.height, bottom)
    if right - left < 8 or bottom - top < 8:
        return None
    return image.crop((left, top, right, bottom))
