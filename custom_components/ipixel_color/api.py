"""iPIXEL Color Bluetooth API client - Refactored version."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

from .bluetooth.client import BluetoothClient
from .device.commands import (
    make_power_command,
    make_brightness_command,
)
from .device.clock import make_clock_mode_command, make_time_command
from .device.text import make_text_command
from .device.image import make_image_command
from .device.info import build_device_info_command, parse_device_response
from .display.preview import render_led_preview
from .display.text_renderer import AUTO_SIZE_PREFIX, BLINK_PREFIX, render_blink_gif, render_text_to_png
from .exceptions import iPIXELConnectionError

_LOGGER = logging.getLogger(__name__)

# While the display is unreachable (e.g. switched off at the mains), try to
# connect at most this often instead of on every update.
OFFLINE_RETRY_INTERVAL = 30  # seconds


class iPIXELAPI:
    """iPIXEL Color device API client - simplified facade."""

    def __init__(self, hass: HomeAssistant, address: str) -> None:
        """Initialize the API client.

        Args:
            hass: Home Assistant instance
            address: Bluetooth MAC address
        """
        self._address = address
        self._bluetooth = BluetoothClient(hass, address)
        self._power_state = False
        self._device_info: dict[str, Any] | None = None
        self._device_response: bytes | None = None
        self._offline_since: float | None = None
        self._next_attempt = 0.0
        # Last successfully sent image as an LED-look preview: (bytes, content type)
        self.preview: tuple[bytes, str] | None = None
        self._preview_listeners: list = []

    def add_preview_listener(self, listener) -> callable:
        """Call listener() after each new preview; returns an unsubscribe function."""
        self._preview_listeners.append(listener)
        return lambda: self._preview_listeners.remove(listener)

    def _set_preview(self, image_bytes: bytes) -> None:
        try:
            self.preview = render_led_preview(image_bytes)
        except Exception as err:  # noqa: BLE001 - a preview must never break an update
            _LOGGER.debug("Could not render preview: %s", err)
            return
        for listener in list(self._preview_listeners):
            listener()

    @property
    def is_offline(self) -> bool:
        """True while the display is known to be unreachable."""
        return self._offline_since is not None

    @property
    def failure_level(self) -> int:
        """Log level for a failed update: ERROR, or DEBUG while offline.

        A display that is switched off would otherwise log an error on every
        update; going offline and coming back are logged once instead.
        """
        return logging.DEBUG if self.is_offline else logging.ERROR

    async def connect(self) -> bool:
        """Connect to the iPIXEL device.

        While the display is unreachable, attempts are limited to one per
        OFFLINE_RETRY_INTERVAL; in between this raises right away.
        """
        now = time.monotonic()
        if self.is_offline and now < self._next_attempt:
            raise iPIXELConnectionError(
                f"Display unreachable, next connection attempt in {self._next_attempt - now:.0f} s"
            )
        try:
            result = await self._bluetooth.connect(self._notification_handler)
        except iPIXELConnectionError as err:
            now = time.monotonic()
            if not self.is_offline:
                self._offline_since = now
                _LOGGER.warning(
                    "iPIXEL display %s is unreachable (%s). Retrying every %d s; "
                    "failed updates are logged at debug level until it is back",
                    self._address, err, OFFLINE_RETRY_INTERVAL,
                )
            self._next_attempt = now + OFFLINE_RETRY_INTERVAL
            raise
        if self.is_offline:
            _LOGGER.warning(
                "iPIXEL display %s is reachable again (after %.0f min)",
                self._address, (time.monotonic() - self._offline_since) / 60,
            )
            self._offline_since = None
        return result
    
    async def disconnect(self) -> None:
        """Disconnect from the device."""
        await self._bluetooth.disconnect()

    async def _reconnect(self) -> bool:
        """Drop the current connection and connect again."""
        await self._bluetooth.disconnect()
        try:
            return await self.connect()
        except iPIXELConnectionError as err:
            _LOGGER.log(self.failure_level, "Reconnect failed: %s", err)
            return False

    async def _send_frames(self, commands: list[bytes]) -> bool:
        """Send image command frames; False as soon as one fails."""
        for i, command in enumerate(commands):
            _LOGGER.debug("Sending pypixelcolor image frame %d/%d: %d bytes", i + 1, len(commands), len(command))
            try:
                success = await self._bluetooth.send_command(command)
            except iPIXELConnectionError as err:
                _LOGGER.debug("Image frame %d/%d not sent: %s", i + 1, len(commands), err)
                return False
            if not success:
                _LOGGER.debug("Failed to send image frame %d/%d", i + 1, len(commands))
                return False
        return True
    
    async def set_power(self, on: bool) -> bool:
        """Set device power state."""
        command = make_power_command(on)
        success = await self._bluetooth.send_command(command)
        
        if success:
            self._power_state = on
            _LOGGER.debug("Power set to %s", "ON" if on else "OFF")
        return success
    
    async def set_brightness(self, brightness: int) -> bool:
        """Set device brightness level.
        
        Args:
            brightness: Brightness level from 1 to 100
            
        Returns:
            True if command was sent successfully
        """
        try:
            command = make_brightness_command(brightness)
            success = await self._bluetooth.send_command(command)
            
            if success:
                _LOGGER.debug("Brightness set to %d", brightness)
            else:
                _LOGGER.error("Failed to set brightness to %d", brightness)
            return success
            
        except ValueError as err:
            _LOGGER.error("Invalid brightness value: %s", err)
            return False
        except Exception as err:
            _LOGGER.error("Error setting brightness: %s", err)
            return False

    async def sync_time(self) -> bool:
        """Sync current time to the device.

        This is useful for keeping the clock display accurate,
        especially after the device has been running for a while.

        Returns:
            True if time was synced successfully
        """
        try:
            time_command = make_time_command()
            success = await self._bluetooth.send_command(time_command)

            if success:
                _LOGGER.debug("Time synchronized to device")
            else:
                _LOGGER.error("Failed to sync time")
            return success

        except Exception as err:
            _LOGGER.error("Error syncing time: %s", err)
            return False

    async def set_clock_mode(
        self,
        style: int = 1,
        date: str = "",
        show_date: bool = True,
        format_24: bool = True
    ) -> bool:
        """Set device to clock display mode.

        Args:
            style: Clock style (0-8)
            date: Date in DD/MM/YYYY format (defaults to today)
            show_date: Whether to show the date
            format_24: Whether to use 24-hour format

        Returns:
            True if command was sent successfully
        """
        try:
            # Set clock mode
            command = make_clock_mode_command(style, date, show_date, format_24)
            success = await self._bluetooth.send_command(command)

            if not success:
                _LOGGER.error("Failed to set clock mode")
                return False

            _LOGGER.info("Clock mode set: style=%d, 24h=%s, show_date=%s",
                       style, format_24, show_date)

            # Sync current time to the device
            time_success = await self.sync_time()
            if not time_success:
                _LOGGER.warning("Clock mode set but time sync failed")

            return success

        except ValueError as err:
            _LOGGER.error("Invalid clock mode parameters: %s", err)
            return False
        except Exception as err:
            _LOGGER.error("Error setting clock mode: %s", err)
            return False
    
    async def get_device_info(self) -> dict[str, Any] | None:
        """Query device information and store it."""
        if self._device_info is not None:
            return self._device_info
            
        try:
            command = build_device_info_command()
            
            # Set up notification response
            self._device_response = None
            response_received = asyncio.Event()
            
            def response_handler(sender: Any, data: bytearray) -> None:
                self._device_response = bytes(data)
                response_received.set()
            
            async def _exchange() -> None:
                # Swap the main notification handler for a temporary one; starting
                # a second one fails with "Notifications are already enabled"
                try:
                    await self._bluetooth._client.stop_notify("0000fa03-0000-1000-8000-00805f9b34fb")
                except Exception as err:  # noqa: BLE001 - not started yet is fine
                    _LOGGER.debug("Could not stop notifications before device info: %s", err)
                await self._bluetooth._client.start_notify(
                    "0000fa03-0000-1000-8000-00805f9b34fb", response_handler
                )
            
                try:
                    # Send command
                    await self._bluetooth._client.write_gatt_char(
                        "0000fa02-0000-1000-8000-00805f9b34fb", command
                    )
                
                    # Wait for response (5 second timeout)
                    await asyncio.wait_for(response_received.wait(), timeout=5.0)
                
                    if self._device_response:
                        self._device_info = parse_device_response(self._device_response)
                    else:
                        raise Exception("No response received")
                    
                finally:
                    await self._bluetooth._client.stop_notify(
                        "0000fa03-0000-1000-8000-00805f9b34fb"
                    )
                    await self._bluetooth._client.start_notify(
                        "0000fa03-0000-1000-8000-00805f9b34fb", self._notification_handler
                    )

            # BlueZ can hang on (Start|Stop)Notify; never let that block setup
            await asyncio.wait_for(_exchange(), timeout=15.0)
            
            _LOGGER.info("Device info retrieved: %s", self._device_info)
            return self._device_info
            
        except Exception as err:
            _LOGGER.warning("Failed to get device info, using 64x16 defaults: %s", err)
            # Return default values
            self._device_info = {
                "width": 64,
                "height": 16,
                "device_type": 0,
                "device_type_str": "Unknown",
                "led_type": 0,
                "mcu_version": "Unknown",
                "wifi_version": "Unknown",
                "has_wifi": False,
                "password_flag": 255
            }
            return self._device_info
    
    def render_image(self, text: str, antialias: bool = True, font_size: float | None = None, font: str | None = None,
                     line_spacing: int = 0, text_color: str = "ffffff", bg_color: str = "000000",
                     corner_text: str | None = None) -> tuple[bytes, str]:
        """Render text as sent to the display: (image bytes, ".png" or ".gif").

        "{blink}..." becomes a GIF with blinking colons that the display
        animates by itself; "{auto}..." picks the largest size up to font_size.
        """
        info = self._device_info or {"width": 64, "height": 16}
        width, height = info["width"], info["height"]
        blink = False
        max_font_size = None
        while text.startswith((BLINK_PREFIX, AUTO_SIZE_PREFIX)):
            if text.startswith(BLINK_PREFIX):
                blink, text = True, text[len(BLINK_PREFIX):]
            else:
                # Never larger than the configured size
                max_font_size, font_size = font_size, None
                text = text[len(AUTO_SIZE_PREFIX):]
        if blink:
            return render_blink_gif(text, width, height, antialias, font_size, font, line_spacing, text_color, bg_color, corner_text, max_font_size), ".gif"
        return render_text_to_png(text, width, height, antialias, font_size, font, line_spacing, text_color, bg_color, corner_text, max_font_size), ".png"

    async def display_text(self, text: str, antialias: bool = True, font_size: float | None = None, font: str | None = None, line_spacing: int = 0, text_color: str = "ffffff", bg_color: str = "000000", corner_text: str | None = None) -> bool:
        """Display text as image using PIL and pypixelcolor with color gradient mapping.

        Args:
            text: Text to display (supports multiline with \n)
            antialias: Enable text antialiasing for smoother rendering
            font_size: Fixed font size in pixels (can be fractional), or None for auto-sizing
            font: Font name from fonts/ folder, or None for default
            line_spacing: Additional spacing between lines in pixels
            text_color: Foreground/text color in hex format (e.g., 'ffffff')
            bg_color: Background color in hex format (e.g., '000000')
            corner_text: Optional small text for the top-right corner
        """
        try:
            # Get device dimensions
            device_info = await self.get_device_info()
            width, height = device_info["width"], device_info["height"]
            png_data, extension = self.render_image(text, antialias, font_size, font, line_spacing, text_color, bg_color, corner_text)

            # Generate image commands using pypixelcolor
            commands = make_image_command(
                image_bytes=png_data,
                file_extension=extension,
                resize_method="crop",
                device_info_dict=device_info
            )

            # Send all command frames; on failure reconnect once and resend.
            # After a restart the link sometimes ends up on an adapter that
            # keeps dropping it; a fresh connection picks the best one again.
            if not await self._send_frames(commands):
                _LOGGER.warning("Sending image failed - reconnecting and retrying once")
                if not await self._reconnect() or not await self._send_frames(commands):
                    _LOGGER.log(self.failure_level, "Display update failed after reconnect")
                    return False

            self._set_preview(png_data)
            _LOGGER.info(
                "Text rendered as image: '%s' (%dx%d, %d bytes %s, %d frames)",
                text,
                width,
                height,
                len(png_data),
                extension[1:].upper(),
                len(commands)
            )
            return True

        except Exception as err:
            _LOGGER.log(self.failure_level, "Error displaying text: %s", err)
            return False

    async def display_text_pypixelcolor(
        self,
        text: str,
        color: str = "ffffff",
        bg_color: str | None = None,
        font: str = "CUSONG",
        animation: int = 0,
        speed: int = 80,
        rainbow_mode: int = 0
    ) -> bool:
        """Display text using pypixelcolor.

        Args:
            text: Text to display (supports emojis)
            color: Text color in hex format (e.g., 'ffffff')
            bg_color: Background color in hex format (e.g., '000000'), or None for transparent
            font: Font name ('CUSONG', 'SIMSUN', 'VCR_OSD_MONO') or file path
            animation: Animation type (0-7)
            speed: Animation speed (0-100)
            rainbow_mode: Rainbow mode (0-9)

        Returns:
            True if text was sent successfully
        """
        try:
            # Get device info for height
            device_info = await self.get_device_info()
            device_height = device_info["height"]

            # Generate text commands using pypixelcolor
            commands = make_text_command(
                text=text,
                color=color,
                bg_color=bg_color,
                font=font,
                animation=animation,
                speed=speed,
                rainbow_mode=rainbow_mode,
                save_slot=0,
                device_height=device_height
            )

            # Send all command frames
            for i, command in enumerate(commands):
                _LOGGER.debug(
                    "Sending pypixelcolor text frame %d/%d: %d bytes",
                    i + 1,
                    len(commands),
                    len(command)
                )
                success = await self._bluetooth.send_command(command)
                if not success:
                    _LOGGER.error("Failed to send text frame %d/%d", i + 1, len(commands))
                    return False

            _LOGGER.info(
                "Pypixelcolor text sent: '%s' (color=%s, bg=%s, font=%s, anim=%d, speed=%d, frames=%d)",
                text,
                color,
                bg_color or "none",
                font,
                animation,
                speed,
                len(commands)
            )
            return True

        except Exception as err:
            _LOGGER.error("Error displaying pypixelcolor text: %s", err)
            return False

    def _notification_handler(self, sender: Any, data: bytearray) -> None:
        """Handle notifications from the device."""
        _LOGGER.debug("Notification from %s: %s", sender, data.hex())
    
    @property
    def is_connected(self) -> bool:
        """Return True if connected to device."""
        return self._bluetooth.is_connected
    
    def assume_power_state(self, on: bool) -> None:
        """Set the cached power state without sending a command (e.g. restored state)."""
        self._power_state = on

    @property
    def power_state(self) -> bool:
        """Return current power state."""
        return self._power_state
    
    @property
    def address(self) -> str:
        """Return device address."""
        return self._address


# Export at module level for convenience
__all__ = ["iPIXELAPI", "iPIXELError", "iPIXELConnectionError", "iPIXELTimeoutError"]
from .exceptions import iPIXELError, iPIXELConnectionError, iPIXELTimeoutError