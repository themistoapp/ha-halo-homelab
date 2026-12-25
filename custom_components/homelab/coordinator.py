"""One coordinator per source."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .adsb import Logbook, snapshot
from .api import AdsbClient, Fr24Client, HomeLabAuthError, HomeLabError, TailwindClient, WeatherClient
from .const import (
    ADSB,
    ADSB_MAX_AGE,
    CONF_ADDRESS,
    CONF_FR24,
    CONF_KEY,
    CONF_SOURCE,
    DAILY_EVERY,
    DOMAIN,
    INTERVALS,
    TAILWIND,
    WEATHER,
    WEATHER_MAX_AGE,
)

_LOGGER = logging.getLogger(__name__)
SAVE_AFTER = 300

type HomeLabEntry = ConfigEntry[HomeLabCoordinator]


def logbook_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    return Store(hass, 1, f"{DOMAIN}.{entry_id}")


class HomeLabCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    config_entry: HomeLabEntry

    def __init__(self, hass: HomeAssistant, entry: HomeLabEntry) -> None:
        source = entry.data[CONF_SOURCE]
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {source}", update_interval=INTERVALS[source])
        self.session = async_get_clientsession(hass)

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self._fetch()
        except HomeLabAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except HomeLabError as err:
            raise UpdateFailed(str(err)) from err

    async def _fetch(self) -> dict[str, Any]:
        raise NotImplementedError

    async def async_stop(self) -> None:
        """Before the entry unloads."""


class AdsbCoordinator(HomeLabCoordinator):
    def __init__(self, hass: HomeAssistant, entry: HomeLabEntry) -> None:
        super().__init__(hass, entry)
        self.client = AdsbClient(self.session, entry.data[CONF_ADDRESS])
        self.feeder = Fr24Client(self.session, entry.data[CONF_FR24]) if entry.data.get(CONF_FR24) else None
        self.store = logbook_store(hass, entry.entry_id)
        self.log = Logbook()

    async def _async_setup(self) -> None:
        self.log = Logbook(await self.store.async_load())

    async def _fetch(self) -> dict[str, Any]:
        aircraft, feeder = await asyncio.gather(self.client.aircraft(), self._feeder())
        data = snapshot(aircraft, await self.client.stats())
        now = dt_util.now()
        # A receiver that has stopped keeps serving its last file.
        data["receiving"] = abs(now.timestamp() - data["receiver_now"]) < ADSB_MAX_AGE
        if data["receiving"]:
            self.log.add(data["heard"], now)
            self.store.async_delay_save(self.log.save, SAVE_AFTER)
        del data["heard"]
        data["fr24"] = self.log.feeder(feeder, now) if self.feeder else None
        return {**data, **self.log.view(now)}

    async def _feeder(self) -> dict[str, Any] | None:
        """A feeder that is off mustn't take the receiver's figures with it."""
        try:
            return await self.feeder.status() if self.feeder else None
        except HomeLabError as err:
            _LOGGER.debug("No answer from the FR24 feeder: %s", err)
            return None

    async def async_stop(self) -> None:
        await self.store.async_save(self.log.save())


class WeatherCoordinator(HomeLabCoordinator):
    def __init__(self, hass: HomeAssistant, entry: HomeLabEntry) -> None:
        super().__init__(hass, entry)
        self.client = WeatherClient(self.session, entry.data[CONF_ADDRESS], entry.data.get(CONF_KEY))
        self._days: list[dict[str, Any]] = []
        self._days_at: datetime | None = None

    async def _fetch(self) -> dict[str, Any]:
        now = dt_util.utcnow()
        data = await self.client.current()
        if self._days_at is None or now - self._days_at >= DAILY_EVERY:
            try:
                self._days = await self.client.daily()
                self._days_at = now
            except HomeLabError as err:
                _LOGGER.debug("No daily figures: %s", err)
        time = dt_util.parse_datetime(str(data["time"]))
        today = dt_util.as_local(time).date().isoformat() if time else ""
        # Just after midnight the last day may still be yesterday's.
        day = next((d for d in self._days if d.get("date") == today), {})
        temps = [t for t in (data.get("temperature_c"),) if t is not None]
        highs, lows = [*temps, *_have(day, "temperature_max_c")], [*temps, *_have(day, "temperature_min_c")]
        return {
            **data,
            "time": time,
            "fresh": bool(data.get("online", True)) and time is not None and now - time < WEATHER_MAX_AGE,
            "high_today": max(highs, default=None),
            "low_today": min(lows, default=None),
            "gust_today": max([*_have(day, "wind_gust_max_kmh"), *_have(data, "wind_gust_kmh")], default=None),
        }


def _have(data: dict[str, Any], key: str) -> list[float]:
    return [data[key]] if data.get(key) is not None else []


class TailwindCoordinator(HomeLabCoordinator):
    def __init__(self, hass: HomeAssistant, entry: HomeLabEntry) -> None:
        super().__init__(hass, entry)
        self.client = TailwindClient(self.session, entry.data[CONF_ADDRESS], entry.data.get(CONF_KEY))
        self.pictures: dict[str, bytes] = {}

    async def _fetch(self) -> dict[str, Any]:
        data = await self.client.status()
        # A board that is off shows nothing.
        on = [slug for slug, board in data["boards"].items() if board.get("online")]
        pictures = await asyncio.gather(*(self.client.picture(slug) for slug in on))
        self.pictures = {slug: picture for slug, picture in zip(on, pictures, strict=True) if picture}
        return data

    @callback
    def each_board(self, add: Callable[[str], None]) -> None:
        """Calls `add` for every board, now and as new ones appear."""
        known: set[str] = set()

        @callback
        def look() -> None:
            for slug in self.data["boards"]:
                if slug not in known:
                    known.add(slug)
                    add(slug)

        look()
        self.config_entry.async_on_unload(self.async_add_listener(look))


COORDINATORS = {ADSB: AdsbCoordinator, WEATHER: WeatherCoordinator, TAILWIND: TailwindCoordinator}
