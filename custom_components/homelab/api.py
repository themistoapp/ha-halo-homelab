"""Reads each source over HTTP. Nothing is ever written to them."""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

from aiohttp import ClientError, ClientSession, ClientTimeout

TIMEOUT = ClientTimeout(total=10)


class HomeLabError(Exception):
    """The source didn't answer, or not with what was expected."""


class HomeLabAuthError(HomeLabError):
    """The source refused the key or token."""


class HomeLabNotFound(HomeLabError):
    """There is nothing at that address."""


def base_url(address: str) -> str:
    """A bare address such as 192.168.0.10:8080 is plain http, as on a home network."""
    address = address.strip().rstrip("/")
    return address if address.startswith(("http://", "https://")) else f"http://{address}"


async def get_json(session: ClientSession, url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    try:
        async with session.get(url, headers=headers, timeout=TIMEOUT) as res:
            if res.status in (401, 403):
                raise HomeLabAuthError(f"{res.status} from {url}")
            if res.status == 404:
                raise HomeLabNotFound(f"404 from {url}")
            if res.status >= 400:
                raise HomeLabError(f"{res.status} from {url}")
            data = await res.json(content_type=None)
    except (ClientError, asyncio.TimeoutError, UnicodeDecodeError, ValueError) as err:
        raise HomeLabError(f"No usable answer from {url}: {type(err).__name__}") from err
    if not isinstance(data, dict):
        raise HomeLabError(f"Unexpected answer from {url}")
    return data


class AdsbClient:
    """readsb's JSON files, as ultrafeeder and tar1090 serve them."""

    def __init__(self, session: ClientSession, address: str) -> None:
        self._session = session
        self._base = base_url(address)
        self._dir: str | None = None

    async def aircraft(self) -> dict[str, Any]:
        if self._dir is None:
            try:
                data = await self._aircraft("/data")
                self._dir = "/data"
            except HomeLabNotFound:
                # tar1090 on its own often sits in a folder.
                data = await self._aircraft("/tar1090/data")
                self._dir = "/tar1090/data"
            return data
        return await self._aircraft(self._dir)

    async def _aircraft(self, folder: str) -> dict[str, Any]:
        data = await get_json(self._session, f"{self._base}{folder}/aircraft.json")
        if not isinstance(data.get("aircraft"), list):
            raise HomeLabError("That address doesn't list aircraft")
        return data

    async def stats(self) -> dict[str, Any]:
        """Extra figures; some receivers don't publish them."""
        try:
            return await get_json(self._session, f"{self._base}{self._dir or '/data'}/stats.json")
        except HomeLabError:
            return {}


class WeatherClient:
    """The station's weather_* functions, on a Supabase REST API."""

    def __init__(self, session: ClientSession, address: str, key: str | None) -> None:
        self._session = session
        base = base_url(address)
        self._base = base if "/rpc" in base else f"{base}/rest/v1/rpc"
        self._headers = {"apikey": key} if key else {}

    async def current(self) -> dict[str, Any]:
        data = await get_json(self._session, f"{self._base}/weather_current", self._headers)
        if "temperature_c" not in data or "time" not in data:
            raise HomeLabError("That address doesn't give a weather reading")
        return data

    async def daily(self) -> list[dict[str, Any]]:
        data = await get_json(self._session, f"{self._base}/weather_daily?days=2", self._headers)
        return [d for d in data.get("days") or [] if isinstance(d, dict)]


class TailwindClient:
    """Tailwind's health check, and each board's status when there is a token."""

    def __init__(self, session: ClientSession, address: str, token: str | None) -> None:
        self._session = session
        self._base = base_url(address)
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}

    async def health(self) -> dict[str, Any]:
        data = await get_json(self._session, f"{self._base}/healthz")
        if not isinstance(data.get("boards"), dict):
            raise HomeLabError("That address isn't Tailwind")
        return data

    async def board(self, slug: str) -> dict[str, Any]:
        root = f"{self._base}/api/{quote(slug, safe='')}"
        online = await get_json(self._session, f"{root}/isOnline", self._headers)
        try:
            status = await get_json(self._session, f"{root}/diagnostics/status", self._headers)
        except HomeLabNotFound:
            status = {}  # The board has never reported.
        return {**status, "online": online.get("online") is True}
