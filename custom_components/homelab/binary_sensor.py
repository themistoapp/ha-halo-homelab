"""Whether each source is working."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import ADSB, CONF_FR24, CONF_SOURCE, GLOW, WEATHER
from .coordinator import HomeLabEntry, TailwindCoordinator
from .entity import HomeLabEntity

PARALLEL_UPDATES = 0
KEYS = {ADSB: "receiving", WEATHER: "fresh"}


async def async_setup_entry(hass: HomeAssistant, entry: HomeLabEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator, source = entry.runtime_data, entry.data[CONF_SOURCE]
    if source == GLOW:
        return
    describe = lambda key: BinarySensorEntityDescription(key=key, device_class=BinarySensorDeviceClass.CONNECTIVITY)  # noqa: E731
    if isinstance(coordinator, TailwindCoordinator):
        coordinator.each_board(lambda board: async_add_entities([HomeLabBinarySensor(coordinator, describe("online"), board)]))
    else:
        async_add_entities([HomeLabBinarySensor(coordinator, describe(KEYS[source]))])
        if entry.data.get(CONF_FR24):
            async_add_entities([FeederBinarySensor(coordinator, describe("fr24"))])


class HomeLabBinarySensor(HomeLabEntity, BinarySensorEntity):
    @property
    def is_on(self) -> bool | None:
        return self.source_data.get(self.entity_description.key)


class FeederBinarySensor(HomeLabBinarySensor):
    @property
    def is_on(self) -> bool | None:
        return self.source_data["fr24"]["connected"]
