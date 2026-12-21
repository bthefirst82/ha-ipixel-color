"""LED-style preview of what was last sent to the display."""
from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageSequence

CELL = 8  # preview pixels per LED
DOT = 6  # diameter of one LED
OFF_COLOR = (32, 32, 32)  # unlit LED
BG_COLOR = (8, 8, 8)


def _led_frame(img: Image.Image) -> Image.Image:
    width, height = img.size
    out = Image.new("RGB", (width * CELL, height * CELL), BG_COLOR)
    draw = ImageDraw.Draw(out)
    offset = (CELL - DOT) // 2
    for y in range(height):
        for x in range(width):
            color = img.getpixel((x, y))
            lit = sum(color) > 30
            x0, y0 = x * CELL + offset, y * CELL + offset
            draw.ellipse([x0, y0, x0 + DOT - 1, y0 + DOT - 1], fill=color if lit else OFF_COLOR)
    return out


def render_led_preview(image_bytes: bytes) -> tuple[bytes, str]:
    """Upscale a PNG or GIF (as sent to the display) to an LED-look image.

    Returns the image bytes and their content type; an animated GIF stays
    animated.
    """
    src = Image.open(io.BytesIO(image_bytes))
    frames, durations = [], []
    for frame in ImageSequence.Iterator(src):
        frames.append(_led_frame(frame.convert("RGB")))
        durations.append(frame.info.get("duration", src.info.get("duration", 500)))
    buffer = io.BytesIO()
    if len(frames) == 1:
        frames[0].save(buffer, format="PNG")
        return buffer.getvalue(), "image/png"
    frames[0].save(buffer, format="GIF", save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, disposal=1)
    return buffer.getvalue(), "image/gif"
