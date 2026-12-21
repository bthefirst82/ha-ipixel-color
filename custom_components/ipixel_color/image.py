"""Preview image of the iPIXEL display content."""
from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import iPIXELAPI
from .const import CONF_ADDRESS, CONF_NAME, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the preview image entity."""
    api = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([iPIXELPreviewImage(hass, api, entry.data[CONF_ADDRESS], entry.data[CONF_NAME])])


class iPIXELPreviewImage(ImageEntity):
    """What was last sent to the display, drawn as LEDs (GIFs stay animated)."""

    _attr_icon = "mdi:led-strip-variant"

    def __init__(self, hass: HomeAssistant, api: iPIXELAPI, address: str, name: str) -> None:
        super().__init__(hass)
        self._api = api
        self._attr_name = "Display preview"
        self._attr_unique_id = f"{address}_preview"
        self._attr_content_type = "image/png"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, address)}, name=name)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._api.add_preview_listener(self._handle_preview))
        if self._api.preview is not None:
            self._handle_preview()

    @callback
    def _handle_preview(self) -> None:
        self._attr_content_type = self._api.preview[1]
        self._attr_image_last_updated = dt_util.utcnow()
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        return self._api.preview[0] if self._api.preview is not None else None
