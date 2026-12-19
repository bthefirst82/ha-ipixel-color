"""Constants for the iPIXEL Color integration."""

DOMAIN = "ipixel_color"
DEFAULT_NAME = "iPIXEL Display"

# Bluetooth UUIDs from protocol documentation
WRITE_UUID = "0000fa02-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000fa03-0000-1000-8000-00805f9b34fb"
CCCD_UUID = "00002902-0000-1000-8000-00805f9b34fb"

# Device discovery
DEVICE_NAME_PREFIX = "LED_BLE_"

# Configuration keys
CONF_ADDRESS = "address"
CONF_NAME = "name"

# Update interval
SCAN_INTERVAL = 30

# Connection settings
CONNECTION_TIMEOUT = 10
RECONNECT_ATTEMPTS = 3
RECONNECT_DELAY = 1  # seconds between retry attempts

# Display modes (based on pypixelcolor capabilities)
MODE_TEXT_IMAGE = "textimage"
MODE_TEXT = "text"
MODE_CLOCK = "clock"

AVAILABLE_MODES = [
    MODE_TEXT_IMAGE,
    MODE_TEXT,
    MODE_CLOCK,
]

DEFAULT_MODE = MODE_TEXT_IMAGE
# Corner text (small text in a display corner, rendered next to the main text)
CORNER_FONT = "3x5-de.ttf"
CORNER_FONT_SIZE = 6  # native pixel size of 3x5-de.ttf (5 px high, sharp)
CORNER_GAP = 1  # free pixels between corner text and main text
CORNER_ICON_GAP = 2  # free pixels between a corner icon and main text

# Native (pixel-sharp) sizes of the bundled bitmap fonts. Auto-sizing snaps
# down to a multiple of these so the pixels stay crisp on the LED matrix.
PIXEL_FONT_BASE_SIZES = {
    "3x5-de.ttf": 6,
    "5x5.ttf": 10,
    "7x5.ttf": 8,
}
