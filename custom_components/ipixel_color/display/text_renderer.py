"""Text rendering for iPIXEL Color displays."""
from __future__ import annotations

import io
import logging

from PIL import Image, ImageDraw, ImageFont

from ..color import hex_to_rgb
from ..const import CORNER_FONT, CORNER_FONT_SIZE, CORNER_GAP, CORNER_ICON_GAP, PIXEL_FONT_BASE_SIZES
from ..fonts import get_font_path
from .icons import BITS_PREFIX, ICON_PREFIX, ICONS, decode_bits

_LOGGER = logging.getLogger(__name__)

# Minimum font size to try
MIN_FONT_SIZE = 4
MARGIN_THRESHOLD = 64  # Pixel brightness threshold for margin detection


def render_text_to_png(text: str, width: int, height: int, antialias: bool = True, font_size: float | None = None, font: str | None = None, line_spacing: int = 0, text_color: str = "ffffff", bg_color: str = "000000", corner_text: str | None = None, max_font_size: float | None = None) -> bytes:
    """Render text to PNG image data with color gradient mapping.

    Args:
        text: Text to render (supports multiline with \n)
        width: Display width in pixels
        height: Display height in pixels
        antialias: Enable antialiasing for smoother text (default: True)
        font_size: Fixed font size in pixels (can be fractional), or None for auto-sizing (default: None)
        font: Font name from fonts/ folder, or None for default (default: None)
        line_spacing: Additional spacing between lines in pixels (default: 0)
        text_color: Foreground/text color in hex format (e.g., 'ffffff') (default: white)
        bg_color: Background color in hex format (e.g., '000000') (default: black)
        corner_text: Optional small text drawn in the top-right corner with the
            3x5 pixel font. The main text is then laid out in the remaining
            space: left of the corner text or below it, whichever allows the
            larger font. "icon:<name>" instead draws a pixel-art icon
            (display/icons.py) on the left, with the main text to its right.

    Returns:
        PNG image data as bytes

    Note:
        Uses linear interpolation to map grayscale values to colors:
        - 0 (black) → bg_color
        - 255 (white) → text_color
        - Intermediate values → interpolated colors
    """
    # Create image with device dimensions
    # Use '1' mode (1-bit) for non-antialiased to get sharper pixels
    image_mode = "RGB" if antialias else "1"
    init_zero = (0, 0, 0) if antialias else 0
    fill = (255, 255, 255) if antialias else 1

    if font_size == 0:
        font_size = None

    img = Image.new(image_mode, (width, height), init_zero)
    draw = ImageDraw.Draw(img)

    # Process multiline text
    lines = text.split('\n')

    # Regions (x, y, w, h) where the main text may be placed
    candidates: list[tuple[int, int, int, int]] = [(0, 0, width, height)]

    corner_text = (corner_text or "").strip()
    # "icon:<name>" draws a pixel-art icon (see icons.py) on the left instead
    # of text in the top-right corner
    corner_icon = None
    if corner_text.startswith(ICON_PREFIX):
        corner_icon = ICONS.get(corner_text[len(ICON_PREFIX):].strip())
        if corner_icon is None:
            _LOGGER.warning("Unknown icon '%s'", corner_text)
            corner_text = ""
    elif corner_text.startswith(BITS_PREFIX):
        # Bitmap drawn elsewhere (e.g. an MDI icon rasterized by the wizard card)
        corner_icon = decode_bits(corner_text)
        if corner_icon is None:
            _LOGGER.warning("Unknown icon '%s'", corner_text)
            corner_text = ""
    if corner_icon is not None:
        corner_w, corner_h = len(corner_icon[0]), len(corner_icon)
    elif corner_text:
        corner_font = get_fixed_font(CORNER_FONT_SIZE, CORNER_FONT)
        c_left, c_top, c_right, c_bottom = _ink_box(draw, corner_text, corner_font)
        corner_w = c_right - c_left
        corner_h = c_bottom - c_top

    if corner_icon is not None:
        candidates = [
            # Icons sit on the left: main text to the right of it, full height
            (corner_w + CORNER_ICON_GAP, 0, max(1, width - corner_w - CORNER_ICON_GAP), height),
            # Below the icon, full width
            (0, corner_h + CORNER_ICON_GAP, width, max(1, height - corner_h - CORNER_ICON_GAP)),
        ]
    elif corner_text:
        candidates = [
            # Left of the corner text, full height
            (0, 0, max(1, width - corner_w - CORNER_GAP), height),
            # Below the corner text, full width
            (0, corner_h + CORNER_GAP, width, max(1, height - corner_h - CORNER_GAP)),
        ]

    # Get font - either fixed size or auto-optimized (largest fitting region wins)
    if font_size is not None:
        region = candidates[0]
        font_obj = get_fixed_font(font_size, font)
    else:
        # A single line that only fits blurred may also be wrapped onto two lines
        line_options = [lines]
        words = text.split(" ")
        if len(lines) == 1 and len(words) > 1:
            line_options += [[" ".join(words[:i]), " ".join(words[i:])] for i in range(1, len(words))]
        base = PIXEL_FONT_BASE_SIZES.get(font or "")
        best_size = 0.0
        region = candidates[0]
        for option_index, option in enumerate(line_options):
            if option_index > 0 and base and best_size >= base:
                break  # the text already fits sharply as given
            for candidate in candidates:
                size = get_optimal_font_size(draw, option, candidate[2], candidate[3], font, line_spacing, max_font_size)
                if size > best_size:
                    best_size, region, lines = size, candidate, option
        font_obj = get_fixed_font(best_size, font)

    main_top, main_height = _draw_lines(draw, lines, font_obj, region, line_spacing, fill)

    if corner_icon is not None:
        # Icons are centered vertically on the main text (or at the top above it)
        if region is candidates[0]:
            icon_y = min(max(0, main_top + (main_height - corner_h) // 2), max(0, height - corner_h))
        else:
            icon_y = 0
        icon_x = 0
        draw.point([(icon_x + x, icon_y + y)
                    for y, row in enumerate(corner_icon)
                    for x, pixel in enumerate(row) if pixel == "#"], fill=fill)
    elif corner_text:
        # Next to the main text the corner text lines up with its top edge;
        # above the main text it sits at the very top.
        corner_y = max(0, main_top) if region is candidates[0] else 0
        draw.text((width - corner_w - c_left, corner_y - c_top), corner_text, font=corner_font, fill=fill)

    # Parse hex colors to RGB tuples using utility function
    try:
        bg_r, bg_g, bg_b = hex_to_rgb(bg_color)
        text_r, text_g, text_b = hex_to_rgb(text_color)
    except (ValueError, IndexError):
        _LOGGER.error("Invalid color format. Using defaults (white text, black background)")
        bg_r, bg_g, bg_b = 0, 0, 0
        text_r, text_g, text_b = 255, 255, 255

    # Apply color gradient mapping using linear interpolation
    # Convert grayscale image to RGB with gradient mapping
    if not antialias:
        # For 1-bit images, convert to grayscale first
        grayscale_img = img.point(lambda x: 255 if x else 0).convert('L')
    else:
        # For RGB images, convert to grayscale
        grayscale_img = img.convert('L')

    # Create RGB image with interpolated colors
    rgb_img = Image.new('RGB', (width, height))
    pixels_gray = grayscale_img.load()
    pixels_rgb = rgb_img.load()

    for y in range(height):
        for x in range(width):
            # Get grayscale value (0-255)
            gray_value = pixels_gray[x, y]

            # Linear interpolation: t = gray_value / 255.0
            # color = bg_color * (1-t) + text_color * t
            t = gray_value / 255.0

            r = int(bg_r * (1 - t) + text_r * t)
            g = int(bg_g * (1 - t) + text_g * t)
            b = int(bg_b * (1 - t) + text_b * t)

            pixels_rgb[x, y] = (r, g, b)

    # Convert to PNG bytes
    png_buffer = io.BytesIO()
    rgb_img.save(png_buffer, format='PNG')
    return png_buffer.getvalue()


# Text starting with this marker is sent as a two-frame GIF in which every
# ":" blinks (0.5 s on, 0.5 s off); the display plays the animation itself.
BLINK_PREFIX = "{blink}"
# Text starting with this marker ignores the fixed font size and uses the
# largest size that fits (pixel fonts: sharp multiples only). Combines with
# BLINK_PREFIX in any order.
AUTO_SIZE_PREFIX = "{auto}"
# Empty glyph as wide as the colon (in the bundled 3x5 font), so switching the
# colon off does not shift the other characters
BLINK_OFF_CHAR = "\u2008"


def render_blink_gif(text: str, width: int, height: int, *args, frame_ms: int = 500, **kwargs) -> bytes:
    """Render text as a looping two-frame GIF: with and without its colons.

    Takes the same arguments as render_text_to_png.
    """
    frames = []
    for variant in (text, text.replace(":", BLINK_OFF_CHAR)):
        png = render_text_to_png(variant, width, height, *args, **kwargs)
        frames.append(Image.open(io.BytesIO(png)).convert("RGB"))
    buffer = io.BytesIO()
    frames[0].save(buffer, format="GIF", save_all=True, append_images=frames[1:],
                   duration=frame_ms, loop=0, disposal=1)
    return buffer.getvalue()


def _ink_box(draw: ImageDraw.ImageDraw, text: str, font_obj) -> tuple[int, int, int, int]:
    """Bounding box of the pixels actually drawn for text at (0, 0).

    textbbox() includes the advance after the last glyph, which for the
    bitmap fonts adds 1-2 px of empty space on the right and keeps text
    from fitting next to the corner text.
    """
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font_obj)
    if right <= left or bottom <= top:
        return left, top, left, top
    pad = 2
    tmp = Image.new("L", (right - left + 2 * pad, bottom - top + 2 * pad), 0)
    ImageDraw.Draw(tmp).text((pad - left, pad - top), text, font=font_obj, fill=255)
    ink = tmp.getbbox()
    if not ink:
        return left, top, left, top
    return (ink[0] - pad + left, ink[1] - pad + top, ink[2] - pad + left, ink[3] - pad + top)


def _draw_lines(draw: ImageDraw.ImageDraw, lines: list[str], font_obj, region: tuple[int, int, int, int], line_spacing: int, fill) -> tuple[int, int]:
    """Draw lines centered (horizontally and vertically) inside region (x, y, w, h).

    Returns (top, height) of the drawn text block.
    """
    region_x, region_y, region_w, region_h = region

    line_data = []
    for line in lines:
        left, top, right, bottom = _ink_box(draw, line, font_obj)
        line_data.append((line, left, top, right - left, bottom - top))

    total_height = sum(data[4] for data in line_data)
    if len(lines) > 1:
        total_height += line_spacing * (len(lines) - 1)

    block_top = region_y + (region_h - total_height) // 2
    current_y = block_top
    for line, left, top, line_width, line_height in line_data:
        x = region_x + (region_w - line_width) // 2 - left
        draw.text((x, current_y - top), line, font=font_obj, fill=fill)
        current_y += line_height + line_spacing
    return block_top, total_height


def _calculate_content_bounds(img: Image.Image) -> tuple[int, int, int, int] | None:
    """Calculate actual content bounds by analyzing pixels.
    
    Args:
        img: Grayscale image with text content
        
    Returns:
        Tuple of (left, top, right, bottom) bounds or None if no content
    """
    width, height = img.size
    pixels = img.load()
    
    # Find top boundary (first row with bright pixels)
    top = None
    for y in range(height):
        for x in range(width):
            if pixels[x, y] > MARGIN_THRESHOLD:
                top = y
                break
        if top is not None:
            break
    
    if top is None:
        return None  # No content found
    
    # Find bottom boundary (last row with bright pixels)
    bottom = None
    for y in range(height - 1, -1, -1):
        for x in range(width):
            if pixels[x, y] > MARGIN_THRESHOLD:
                bottom = y + 1  # +1 because we want inclusive bounds
                break
        if bottom is not None:
            break
    
    # Find left boundary (first column with bright pixels)
    left = None
    for x in range(width):
        for y in range(top, bottom):
            if pixels[x, y] > MARGIN_THRESHOLD:
                left = x
                break
        if left is not None:
            break
    
    # Find right boundary (last column with bright pixels)
    right = None
    for x in range(width - 1, -1, -1):
        for y in range(top, bottom):
            if pixels[x, y] > MARGIN_THRESHOLD:
                right = x + 1  # +1 because we want inclusive bounds
                break
        if right is not None:
            break
    
    if left is None or right is None:
        return None
    
    _LOGGER.debug("Content bounds: left=%d, top=%d, right=%d, bottom=%d (content: %dx%d)", 
                 left, top, right, bottom, right - left, bottom - top)
    
    return left, top, right, bottom


def get_fixed_font(size: float, font_name: str | None = None) -> ImageFont.FreeTypeFont:
    """Get font with fixed size.
    
    Args:
        size: Font size in pixels (can be fractional)
        font_name: Optional font name from fonts/ folder
        
    Returns:
        Font object with the specified size
    """
    try:
        # Try to load custom font from fonts/ folder first
        if font_name:
            font_path = get_font_path(font_name)
            if font_path:
                try:
                    return ImageFont.truetype(str(font_path), size)
                except Exception as e:
                    _LOGGER.warning("Could not load custom font %s: %s", font_name, e)

        # Use default font if custom font failed or not specified
        return ImageFont.load_default()
    except Exception as e:
        _LOGGER.warning("Error loading font size %.1f: %s, using default", size, e)
        return ImageFont.load_default()


def _text_fits(draw: ImageDraw.ImageDraw, lines: list[str], font_obj, max_width: int, max_height: int, line_spacing: int) -> bool:
    """Return True if all lines fit within max_width x max_height."""
    total_height = 0
    for line in lines:
        left, top, right, bottom = _ink_box(draw, line, font_obj)
        if right - left > max_width:
            return False
        total_height += bottom - top
    total_height += line_spacing * max(0, len(lines) - 1)
    return total_height <= max_height


def get_optimal_font(draw: ImageDraw.Draw, lines: list[str],
                     max_width: int, max_height: int, font_name: str | None = None, line_spacing: int = 0) -> ImageFont.FreeTypeFont:
    """Find the largest font that fits all text within dimensions."""
    return get_fixed_font(get_optimal_font_size(draw, lines, max_width, max_height, font_name, line_spacing), font_name)


def get_optimal_font_size(draw: ImageDraw.Draw, lines: list[str],
                          max_width: int, max_height: int, font_name: str | None = None, line_spacing: int = 0,
                          max_font_size: float | None = None) -> float:
    """Find the largest font size that fits all text within dimensions.

    For the bundled bitmap fonts only whole multiples of the font's native
    size are considered, so every glyph pixel maps onto whole LED pixels.
    
    Args:
        draw: ImageDraw object for text measurement
        lines: List of text lines to render
        max_width: Maximum width in pixels
        max_height: Maximum height in pixels
        font_name: Optional font name from fonts/ folder
        line_spacing: Additional spacing between lines in pixels
        
    Returns:
        Optimal font for the text
    """
    # Bitmap fonts: only whole multiples of the native size render crisply,
    # so test those directly (largest first).
    base = PIXEL_FONT_BASE_SIZES.get(font_name or "")
    if base:
        # A font's pixel size is larger than its glyph height, so start well above max_height.
        start = int((2 * max_height) // base + 1) * base
        if max_font_size:
            start = min(start, int(max_font_size // base) * base)
        for size in range(start, 0, -base):
            if _text_fits(draw, lines, get_fixed_font(size, font_name), max_width, max_height, line_spacing):
                _LOGGER.debug("Using pixel font size: %d", size)
                return float(size)

    # Compute theoretical optimal size based on text proportions
    # Start with a baseline font to measure proportions
    baseline_size = 100.0
    baseline_font = get_fixed_font(baseline_size, font_name)
    
    # Find the longest line to determine width constraint
    longest_line = max(lines, key=len) if lines else ""
    
    # Measure baseline dimensions
    bbox = draw.textbbox((0, 0), longest_line, font=baseline_font)
    baseline_width = bbox[2] - bbox[0]
    baseline_line_height = bbox[3] - bbox[1]
    
    # Calculate total height with line spacing
    total_baseline_height = baseline_line_height * len(lines)
    if len(lines) > 1:
        total_baseline_height += line_spacing * (len(lines) - 1)
    
    # Calculate theoretical optimal size based on proportions
    width_ratio = max_width / baseline_width if baseline_width > 0 else 1.0
    height_ratio = max_height / total_baseline_height if total_baseline_height > 0 else 1.0
    theoretical_size = baseline_size * min(width_ratio, height_ratio)
    
    # Clamp to reasonable range
    theoretical_size = max(1.0, min(theoretical_size, min(max_height, max_width)))
    
    _LOGGER.debug("Theoretical optimal size: %.1f (width_ratio: %.2f, height_ratio: %.2f)",
                 theoretical_size, width_ratio, height_ratio)
    
    # Try sizes around the theoretical optimal with fine increments
    best_font = None
    best_size = 0.0
    
    # Test 3 iterations with refinement
    test_ranges = [
        (theoretical_size * 0.7, theoretical_size * 1.3, 2.0),  # Coarse: ±30% with 2.0 step
        (best_size - 2.0, best_size + 2.0, 0.5),                # Medium: ±2 with 0.5 step  
        (best_size - 0.5, best_size + 0.5, 0.1),                # Fine: ±0.5 with 0.1 step
    ]
    
    for iteration, (start, end, step) in enumerate(test_ranges):
        if iteration > 0 and best_size == 0:
            break  # Skip refinement if no valid size found
            
        current_start = max(1.0, start if iteration == 0 else start)
        current_end = min(min(max_height, max_width), end if iteration == 0 else end)
        
        size = current_start
        while size <= current_end:
            try:
                # Try to load font at this size
                font = None
                if font_name:
                    font_path = get_font_path(font_name)
                    if font_path:
                        try:
                            font = ImageFont.truetype(str(font_path), size)
                        except Exception as e:
                            _LOGGER.debug("Custom font %s failed at size %.1f: %s", font_name, size, e)
                
                # Use default font if custom font failed or not specified
                if font is None:
                    font = ImageFont.load_default()
                
                # Check if all lines fit within dimensions
                fits = True
                total_height = 0
                
                for line in lines:
                    bbox = draw.textbbox((0, 0), line, font=font)
                    text_width = bbox[2] - bbox[0]
                    text_height = bbox[3] - bbox[1]
                    
                    # Check if line fits horizontally
                    if text_width > max_width:
                        fits = False
                        break
                        
                    total_height += text_height
                
                # Add line spacing to total height
                if len(lines) > 1:
                    total_height += line_spacing * (len(lines) - 1)
                
                # Check if all lines fit vertically
                if total_height > max_height:
                    fits = False
                
                if fits and size > best_size:
                    best_size = size
                    best_font = font
                    _LOGGER.debug("Iteration %d: Found better size: %.1f (total height: %d/%d)", 
                                iteration + 1, size, total_height, max_height)
                    
            except Exception as e:
                _LOGGER.debug("Font size %.1f failed: %s", size, e)
            
            size += step
    
    # Return best size found
    if best_font:
        _LOGGER.debug("Using optimal font size: %.1f", best_size)
        return best_size

    # Fallback to minimum font size
    _LOGGER.warning("Using fallback font - text may not fit optimally")
    return 1.0