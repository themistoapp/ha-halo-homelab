"""HomeLab: an ADS-B receiver, a weather station and Tailwind in Home Assistant."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_SOURCE
from .coordinator import COORDINATORS, HomeLabEntry, logbook_store

PLATFORMS = [Platform.BINARY_SENSOR, Platform.IMAGE, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: HomeLabEntry) -> bool:
    coordinator = COORDINATORS[entry.data[CONF_SOURCE]](hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HomeLabEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: HomeLabEntry) -> None:
    await logbook_store(hass, entry.entry_id).async_remove()
