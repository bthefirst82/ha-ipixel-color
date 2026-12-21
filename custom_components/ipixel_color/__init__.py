"""The iPIXEL Color integration."""
from __future__ import annotations

import base64
import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .api import iPIXELAPI, iPIXELConnectionError, iPIXELTimeoutError
from .const import DOMAIN, CONF_ADDRESS, CONF_NAME

_LOGGER = logging.getLogger(__name__)

# Platforms supported by this integration
PLATFORMS: list[Platform] = [Platform.SWITCH, Platform.TEXT, Platform.SENSOR, Platform.SELECT, Platform.NUMBER, Platform.BUTTON, Platform.LIGHT, Platform.IMAGE]

# Type alias for iPIXEL config entries

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# Dashboard card with a live preview (add as a Lovelace resource of type module)
CARD_URL = "/ipixel_color/ipixel-wizard-card.js"

PREVIEW_SCHEMA = vol.Schema({
    vol.Required("text"): cv.string,
    vol.Optional("corner", default=""): cv.string,
    vol.Optional("include_icons", default=False): cv.boolean,
})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the preview service and serve the wizard card."""
    from .common import render_preview_image
    from .display.icons import ICONS

    async def _render_preview(call: ServiceCall) -> ServiceResponse:
        apis = hass.data.get(DOMAIN, {})
        entry = next((e for e in hass.config_entries.async_entries(DOMAIN) if e.entry_id in apis), None)
        if entry is None:
            raise HomeAssistantError("No iPIXEL display is loaded")
        image, content_type = await render_preview_image(
            hass, entry.data[CONF_NAME], apis[entry.entry_id], call.data["text"], call.data["corner"])
        response = {"image": f"data:{content_type};base64,{base64.b64encode(image).decode()}"}
        if call.data["include_icons"]:
            response["icons"] = ICONS
        return response

    hass.services.async_register(DOMAIN, "render_preview", _render_preview,
                                 schema=PREVIEW_SCHEMA, supports_response=SupportsResponse.ONLY)
    await hass.http.async_register_static_paths([
        StaticPathConfig(CARD_URL, str(Path(__file__).parent / "www" / "ipixel-wizard-card.js"), False)
    ])
    return True



async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up iPIXEL Color from a config entry."""
    address = entry.data[CONF_ADDRESS]
    name = entry.data[CONF_NAME]
    
    _LOGGER.debug("Setting up iPIXEL Color for %s (%s)", name, address)
    
    # Create API instance with hass for Bluetooth proxy support
    api = iPIXELAPI(hass, address)
    
    # Test connection
    try:
        if not await api.connect():
            raise ConfigEntryNotReady(f"Failed to connect to iPIXEL device at {address}")
        
        _LOGGER.info("Successfully connected to iPIXEL device %s", address)
        
        # Get device info for sensors
        await api.get_device_info()
        
    except iPIXELTimeoutError as err:
        _LOGGER.warning("Connection timeout to iPIXEL device %s: %s", address, err)
        raise ConfigEntryNotReady(f"Connection timeout: {err}") from err
        
    except iPIXELConnectionError as err:
        _LOGGER.warning("Failed to connect to iPIXEL device %s: %s", address, err)
        raise ConfigEntryNotReady(f"Connection failed: {err}") from err
    
    # Store API instance in hass.data
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = api
    entry.runtime_data = api
    
    # Set up platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("Unloading iPIXEL Color integration")
    
    # Unload platforms
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        # Disconnect from device
        api: iPIXELAPI = hass.data[DOMAIN].pop(entry.entry_id)
        try:
            await api.disconnect()
            _LOGGER.debug("Disconnected from iPIXEL device")
        except Exception as err:
            _LOGGER.error("Error disconnecting from device: %s", err)
    
    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry."""
    await async_unload_entry(hass, entry)
    await async_setup_entry(hass, entry)