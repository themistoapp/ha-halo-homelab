"""What each Tailwind board is showing."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity, ImageEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import HomeLabEntry, TailwindCoordinator
from .entity import HomeLabEntity

PARALLEL_UPDATES = 0
PREVIEW = ImageEntityDescription(key="preview")


async def async_setup_entry(
    hass: HomeAssistant, entry: HomeLabEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if isinstance(coordinator, TailwindCoordinator):
        coordinator.each_board(lambda board: async_add_entities([BoardPicture(hass, coordinator, board)]))


class BoardPicture(HomeLabEntity, ImageEntity):
    """The picture read with the rest of the figures, so looking at it never asks Tailwind again."""

    coordinator: TailwindCoordinator
    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, coordinator: TailwindCoordinator, board: str) -> None:
        HomeLabEntity.__init__(self, coordinator, PREVIEW, board)
        ImageEntity.__init__(self, hass)
        self._picture: bytes | None = None
        self._take()

    def _take(self) -> None:
        picture = self.coordinator.pictures.get(self.board)
        # The state is when the picture last changed, not when it was last read.
        if picture and picture != self._picture:
            self._attr_image_last_updated = dt_util.utcnow()
        self._picture = picture

    @callback
    def _handle_coordinator_update(self) -> None:
        self._take()
        super()._handle_coordinator_update()

    @property
    def available(self) -> bool:
        return super().available and self._picture is not None

    async def async_image(self) -> bytes | None:
        return self._picture
