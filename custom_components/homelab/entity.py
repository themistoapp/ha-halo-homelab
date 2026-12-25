"""What every HomeLab entity shares."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import base_url
from .const import CONF_ADDRESS, CONF_SOURCE, DOMAIN, TITLES
from .coordinator import HomeLabCoordinator


class HomeLabEntity(CoordinatorEntity[HomeLabCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: HomeLabCoordinator, description: EntityDescription, board: str | None = None) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.entity_description = description
        self.board = board
        self._attr_translation_key = description.key
        if board:
            self._attr_unique_id = f"{entry.entry_id}_{board}_{description.key}"
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{entry.entry_id}_{board}")}, name=f"Tailwind {coordinator.data['boards'][board].get('name') or board}", manufacturer="Tailwind", model=coordinator.data["boards"][board].get("hardware"), via_device=(DOMAIN, entry.entry_id)
            )
        else:
            self._attr_unique_id = f"{entry.entry_id}_{description.key}"
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, entry.entry_id)}, name=TITLES[entry.data[CONF_SOURCE]], manufacturer="HomeLab", entry_type=DeviceEntryType.SERVICE, configuration_url=base_url(entry.data[CONF_ADDRESS]) if CONF_ADDRESS in entry.data else None
            )

    @property
    def available(self) -> bool:
        return super().available and (not self.board or self.board in self.coordinator.data["boards"])

    @property
    def source_data(self) -> dict:
        data = self.coordinator.data
        return data["boards"].get(self.board, {}) if self.board else data
