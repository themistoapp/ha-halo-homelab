"""Gas from a UK smart meter, through Hildebrand's Glow (Bright) service.

Readings arrive late, so a sensor's state can't place them at the right time. They are written instead to
Home Assistant's long-term statistics, hour by hour with their real times, so every day starts at midnight.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMeanType, StatisticMetaData
from homeassistant.components.recorder.statistics import async_add_external_statistics, get_last_statistics, statistics_during_period
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import EnergyConverter

from .api import HomeLabAuthError, HomeLabError, HomeLabNotFound
from .const import DOMAIN

URL = "https://api.glowmarkt.com/api/v0-1"
# The Bright app's public id, which every individual user's requests carry.
APPLICATION = "b0f1b774-a586-4f72-9edd-27ead8aa7a8d"
TIMEOUT = ClientTimeout(total=30)
HALF_HOUR, HOUR = timedelta(minutes=30), timedelta(hours=1)
# The most half-hourly readings the service gives at once.
CHUNK = timedelta(days=10)

Readings = dict[datetime, float]


class GlowClient:
    def __init__(self, session: ClientSession, email: str, password: str) -> None:
        self._session = session
        self._login = {"username": email, "password": password}
        self._token: str | None = None
        self.use: str | None = None
        self.cost: str | None = None

    async def _call(self, method: str, path: str, **kwargs: Any) -> tuple[int, Any]:
        headers = {"applicationId": APPLICATION, **({"token": self._token} if self._token else {})}
        try:
            async with self._session.request(method, f"{URL}/{path}", headers=headers, timeout=TIMEOUT, **kwargs) as res:
                return res.status, await res.json(content_type=None) if res.status == 200 else None
        except (ClientError, asyncio.TimeoutError, ValueError) as err:
            raise HomeLabError(f"No usable answer from Glow: {type(err).__name__}") from err

    async def _sign_in(self) -> None:
        self._token = None
        status, data = await self._call("POST", "auth", json=self._login)
        if status in (400, 401, 403) or (isinstance(data, dict) and data.get("valid") is False):
            raise HomeLabAuthError("Glow refused the email or password")
        if not isinstance(data, dict) or not data.get("token"):
            raise HomeLabError(f"Glow couldn't sign in ({status})")
        self._token = data["token"]

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if not self._token:
            await self._sign_in()
        status, data = await self._call("GET", path, params=params)
        if status in (401, 403):
            # A sign-in lasts some days.
            await self._sign_in()
            status, data = await self._call("GET", path, params=params)
        if status != 200:
            raise HomeLabError(f"{status} from Glow")
        return data

    async def find_gas(self) -> None:
        for home in await self._get("virtualentity") or []:
            found = {r.get("classifier"): r.get("resourceId") for r in (await self._get(f"virtualentity/{home['veId']}/resources") or {}).get("resources") or []}
            if found.get("gas.consumption"):
                self.use, self.cost = found["gas.consumption"], found.get("gas.consumption.cost")
                return
        raise HomeLabNotFound("That account has no gas meter")

    async def catch_up(self) -> None:
        """Asks Glow to fetch what the meter network has. Readings are still given without it."""
        for resource in filter(None, (self.use, self.cost)):
            try:
                await self._get(f"resource/{resource}/catchup")
            except HomeLabAuthError:
                raise
            except HomeLabError:
                pass

    async def tariff(self) -> dict[str, float]:
        """The unit rate and daily standing charge in pounds, as far as Glow knows them."""
        for resource in filter(None, (self.use, self.cost)):
            try:
                data = await self._get(f"resource/{resource}/tariff")
            except HomeLabAuthError:
                raise
            except HomeLabError:
                continue
            for plan in (data.get("data") if isinstance(data, dict) else None) or []:
                rates = (plan.get("currentRates") if isinstance(plan, dict) else None) or {}
                if found := {k: v / 100 for k, v in (("rate", _number(rates.get("rate"))), ("standing", _number(rates.get("standingCharge")))) if v}:
                    return found
        return {}

    async def _readings(self, resource: str, start: datetime, end: datetime, unit: str) -> Readings:
        data = await self._get(
            f"resource/{resource}/readings",
            {"from": f"{start:%Y-%m-%dT%H:%M:%S}", "to": f"{end - HALF_HOUR:%Y-%m-%dT%H:%M:%S}", "period": "PT30M", "offset": 0, "function": "sum", "nulls": 1},
        )
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise HomeLabError("Unexpected answer from Glow")
        if data["data"] and str(data.get("units")).lower() != unit:
            raise HomeLabError(f"Glow gave readings in {data.get('units')}, not {unit}")
        out = {dt_util.utc_from_timestamp(t): float(v) for t, v, *_ in data["data"] if v is not None and v >= 0}
        return {t: v for t, v in out.items() if start <= t < end}

    async def chunk(self, start: datetime, end: datetime) -> tuple[Readings, Readings]:
        """kWh and pounds for each half hour, for at most ten days. Missing readings are left out."""
        use = await self._readings(self.use, start, end, "kwh")
        cost = await self._readings(self.cost, start, end, "pence") if use and self.cost else {}
        return use, {t: v / 100 for t, v in cost.items()}


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def priced(use: Readings, cost: Readings, rate: float | None) -> Readings:
    """Glow's own costs, with those it left out, or gave as nothing for gas that was used, worked out from the rate."""
    out = {t: v for t, v in cost.items() if v or not use.get(t)}
    if rate:
        out |= {t: v * rate for t, v in use.items() if t not in out}
    return out


def includes_standing(use: Readings, cost: Readings, rate: float | None, standing: float | None) -> bool:
    """Whether Glow's costs already hold the standing charge: what is left of a full day after paying for its gas."""
    if not rate or not standing:
        return False
    days: dict[datetime, list[datetime]] = {}
    for t in use:
        if t in cost:
            days.setdefault(dt_util.start_of_local_day(dt_util.as_local(t)), []).append(t)
    left = [sum(cost[t] - use[t] * rate for t in slots) for slots in days.values() if len(slots) >= 46 and any(cost[t] for t in slots)]
    return bool(left) and median(left) > standing / 2


def daily(use: Readings, standing: float | None) -> Readings:
    """The standing charge at the start of each day that has readings."""
    return {dt_util.start_of_local_day(dt_util.as_local(t)).astimezone(dt_util.UTC): standing for t in use} if standing else {}


def statistic_id(resource: str, kind: str) -> str:
    return f"{DOMAIN}:gas_{resource.replace('-', '')}_{kind}".lower()


def by_hour(readings: Readings) -> Readings:
    hours: Readings = {}
    for time, value in readings.items():
        hour = time.replace(minute=0, second=0, microsecond=0)
        hours[hour] = hours.get(hour, 0.0) + value
    return hours


async def last_hour(hass: HomeAssistant, stat_id: str) -> tuple[datetime, float] | None:
    rows = (await get_instance(hass).async_add_executor_job(get_last_statistics, hass, 1, stat_id, False, {"sum"})).get(stat_id)
    return (dt_util.utc_from_timestamp(rows[0]["start"]), rows[0]["sum"] or 0.0) if rows else None


async def async_write(hass: HomeAssistant, stat_id: str, name: str, readings: Readings) -> None:
    """Adds hours, or corrects ones already there, and carries the running total through all that follow."""
    hours = by_hour(readings)
    if not hours:
        return
    start = min(hours)
    found = await get_instance(hass).async_add_executor_job(statistics_during_period, hass, start, None, {stat_id}, "hour", None, {"state", "sum"})
    rows = found.get(stat_id, [])
    if rows:
        total = (rows[0]["sum"] or 0.0) - (rows[0]["state"] or 0.0)
    else:
        last = await last_hour(hass, stat_id)
        total = last[1] if last else 0.0
    merged = {**{dt_util.utc_from_timestamp(r["start"]): r["state"] or 0.0 for r in rows}, **hours}
    stats = []
    for hour in sorted(merged):
        total += merged[hour]
        stats.append(StatisticData(start=hour, state=merged[hour], sum=total))
    energy = stat_id.endswith("_energy")
    async_add_external_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.NONE, has_sum=True, name=name, source=DOMAIN, statistic_id=stat_id,
            unit_class=EnergyConverter.UNIT_CLASS if energy else None, unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR if energy else "GBP",
        ),
        stats,
    )  # fmt: skip
