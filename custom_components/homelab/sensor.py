"""Every figure as a sensor."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass as Kind
from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.components.sensor import SensorStateClass as Stat
from homeassistant.const import (
    DEGREE,
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfEnergy,
    UnitOfLength,
    UnitOfPrecipitationDepth,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolumetricFlux,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import ADSB, CONF_FR24, CONF_SOURCE, GLOW, WEATHER
from .coordinator import HomeLabEntry, TailwindCoordinator
from .entity import HomeLabEntity

PARALLEL_UPDATES = 0
Data = dict[str, Any]


@dataclass(frozen=True, kw_only=True)
class HomeLabSensorDescription(SensorEntityDescription):
    value: Callable[[Data], Any]
    attrs: Callable[[Data], Data] | None = None


# Kept as they are, even where Home Assistant is set to metric.
AVIATION = (UnitOfLength.NAUTICAL_MILES, UnitOfLength.FEET, UnitOfSpeed.KNOTS)


def _s(key: str, value: Callable[[Data], Any] | None = None, unit: str | None = None, kind: Kind | None = None, stat: Stat | None = Stat.MEASUREMENT, places: int | None = None, **more: Any) -> HomeLabSensorDescription:
    if unit in AVIATION:
        more.setdefault("suggested_unit_of_measurement", unit)
    return HomeLabSensorDescription(
        key=key, value=value or (lambda d: d.get(key)), native_unit_of_measurement=unit, device_class=kind, state_class=stat, suggested_display_precision=places, **more
    )


def _pick(key: str, field: str) -> Callable[[Data], Any]:
    return lambda d: (d.get(key) or {}).get(field)


def _who(key: str) -> Callable[[Data], Data]:
    return lambda d: {k: v for k, v in (d.get(key) or {}).items() if k in ("flight", "type", "at")}


NMI, FT, MM, KMH = UnitOfLength.NAUTICAL_MILES, UnitOfLength.FEET, UnitOfPrecipitationDepth.MILLIMETERS, UnitOfSpeed.KILOMETERS_PER_HOUR
HEALTH: dict[str, Any] = {"entity_category": EntityCategory.DIAGNOSTIC}

# Everything the Halo flights card reads, on the one sensor. None of it is recorded: the other sensors keep the history.
CARD = [
    "receiver_now", "receiving", "with_position", "messages_per_second", "positions_per_second", "range", "range_best", "planes", "radar", "seen_today", "hours", "busiest_hour",
    "furthest_today", "record", "new_types", "closest", "highest", "fastest", "military", "helicopters", "common_type", "signal", "noise", "strong", "since", "peak", "gain", "ppm", "cpu", "dropped", "fr24",
]

ADSB_SENSORS = [
    _s("aircraft", lambda d: d["count"], "aircraft", attrs=lambda d: {k: d.get(k) for k in CARD}),
    _s("seen_today", unit="aircraft", stat=Stat.TOTAL_INCREASING),
    _s("furthest_today", _pick("furthest_today", "distance"), NMI, Kind.DISTANCE, None, 0, attrs=_who("furthest_today")),
    _s("record", _pick("record", "distance"), NMI, Kind.DISTANCE, None, 0, attrs=_who("record")),
    _s("closest", _pick("closest", "value"), NMI, Kind.DISTANCE, places=1, attrs=_who("closest")),
    _s("highest", _pick("highest", "value"), FT, Kind.DISTANCE, places=0, attrs=_who("highest")),
    _s("fastest", _pick("fastest", "value"), UnitOfSpeed.KNOTS, Kind.SPEED, places=0, attrs=_who("fastest")),
    _s("military", unit="aircraft"),
    _s("helicopters", unit="aircraft"),
    _s("new_types", lambda d: len(d["new_types"]), "types", None, None, attrs=lambda d: {"types": d["new_types"]}),
    _s("range", lambda d: d["range"], UnitOfLength.METERS, Kind.DISTANCE, places=0, suggested_unit_of_measurement=NMI),
    _s("messages_per_second", unit="msg/s", places=0, **HEALTH),
    _s("positions_per_second", unit="pos/s", places=1, **HEALTH),
    _s("signal", unit="dBFS", places=1, **HEALTH),
    _s("noise", unit="dBFS", places=1, **HEALTH),
    _s("strong", unit=PERCENTAGE, places=1, **HEALTH),
    _s("peak", unit="dBFS", places=1, **HEALTH),
    _s("gain", unit="dB", places=1, **HEALTH),
    _s("ppm", unit="ppm", places=1, **HEALTH),
    _s("cpu", unit=PERCENTAGE, places=0, **HEALTH),
    _s("dropped", unit=PERCENTAGE, places=1, **HEALTH),
    _s("since", lambda d: dt_util.utc_from_timestamp(int(d["since"])) if d["since"] else None, kind=Kind.TIMESTAMP, stat=None, **HEALTH),
]
# Only with the feeder's address.
FEEDER_SENSORS = [
    _s("fr24_aircraft", _pick("fr24", "aircraft"), "aircraft"),
    _s("fr24_since", lambda d: dt_util.utc_from_timestamp(d["fr24"]["since"]) if d["fr24"]["since"] else None, kind=Kind.TIMESTAMP, stat=None, **HEALTH),
]

WEATHER_SENSORS = [
    _s("temperature", lambda d: d.get("temperature_c"), UnitOfTemperature.CELSIUS, Kind.TEMPERATURE, places=1),
    _s("high_today", unit=UnitOfTemperature.CELSIUS, kind=Kind.TEMPERATURE, stat=None, places=1),
    _s("low_today", unit=UnitOfTemperature.CELSIUS, kind=Kind.TEMPERATURE, stat=None, places=1),
    _s("humidity", lambda d: d.get("humidity_pct"), PERCENTAGE, Kind.HUMIDITY, places=0),
    _s("pressure", lambda d: d.get("pressure_hpa"), UnitOfPressure.HPA, Kind.ATMOSPHERIC_PRESSURE, places=0),
    _s("pressure_change", lambda d: d.get("pressure_change_3h_hpa"), UnitOfPressure.HPA, places=1),
    _s("pressure_trend", stat=None),
    _s("wind_speed", lambda d: d.get("wind_kmh"), KMH, Kind.WIND_SPEED, places=0),
    _s("wind_gust", lambda d: d.get("wind_gust_kmh"), KMH, Kind.WIND_SPEED, places=0),
    _s("gust_today", unit=KMH, kind=Kind.WIND_SPEED, stat=None, places=0),
    _s("wind_direction", lambda d: d.get("wind_direction_deg"), DEGREE, Kind.WIND_DIRECTION, Stat.MEASUREMENT_ANGLE, attrs=lambda d: {"compass": d.get("wind_direction")}),
    _s("rain_today", lambda d: d.get("rain_today_mm"), MM, Kind.PRECIPITATION, Stat.TOTAL_INCREASING, 1),
    _s("rain_last_hour", lambda d: d.get("rain_last_hour_mm"), MM, Kind.PRECIPITATION, None, 1),
    _s("rain_last_day", lambda d: d.get("rain_last_24h_mm"), MM, Kind.PRECIPITATION, None, 1),
    _s("rain_rate", lambda d: d.get("rain_rate_mm_h"), UnitOfVolumetricFlux.MILLIMETERS_PER_HOUR, Kind.PRECIPITATION_INTENSITY, places=1),
    # About the station itself. Unknown until it reports them.
    _s("wifi_signal", lambda d: d.get("wifi_signal_dbm"), SIGNAL_STRENGTH_DECIBELS_MILLIWATT, Kind.SIGNAL_STRENGTH, places=0, **HEALTH),
    _s("uptime", lambda d: d["uptime_s"] / 3600 if d.get("uptime_s") is not None else None, UnitOfTime.HOURS, Kind.DURATION, None, 0, **HEALTH),
    _s("version", lambda d: d.get("app_version"), stat=None, **HEALTH),
]
READ_AT = _s("last_reading", lambda d: d["time"], kind=Kind.TIMESTAMP, stat=None, **HEALTH)

# No state class: the dated statistics are the history, and Home Assistant would otherwise keep a second, misdated one.
GLOW_SENSORS = [
    _s("gas_today", unit=UnitOfEnergy.KILO_WATT_HOUR, kind=Kind.ENERGY, stat=None, places=1, attrs=lambda d: {"use_statistic": d["statistics"]["energy"], "cost_statistic": d["statistics"]["cost"], "standing_statistic": None if d["standing_included"] else d["statistics"]["standing"], "latest": d["time"].isoformat() if d["time"] else None, "arrived": d["arrived"]}),
    _s("gas_cost_today", unit="GBP", kind=Kind.MONETARY, stat=None, places=2),
    _s("rate", unit="GBP/kWh", stat=None, places=4),
    _s("standing", unit="GBP/d", stat=None, places=4),
    READ_AT,
]

TAILWIND_SENSORS = [
    _s("boards_online", lambda d: d["online"], "boards"),
    _s("boards_total", lambda d: d["total"], "boards", stat=None, **HEALTH),
    _s("built", lambda d: dt_util.parse_datetime(d["built"]) if d["built"] else None, kind=Kind.TIMESTAMP, stat=None, **HEALTH),
]
# Only with the diagnostics token.
SERVER_SENSORS = [
    _s("version", stat=None, **HEALTH),
    _s("started", lambda d: dt_util.parse_datetime(d["started"]) if d["started"] else None, kind=Kind.TIMESTAMP, stat=None, **HEALTH),
]
BOARD_SENSORS = [
    _s("cards", unit="cards"),
    _s("wifi_signal", lambda d: d.get("wifiRssiDbm"), SIGNAL_STRENGTH_DECIBELS_MILLIWATT, Kind.SIGNAL_STRENGTH, **HEALTH),
    _s("uptime", lambda d: d["uptimeMs"] / 3_600_000 if d.get("uptimeMs") is not None else None, UnitOfTime.HOURS, Kind.DURATION, None, 0, **HEALTH),
    _s("firmware", lambda d: d.get("firmware"), stat=None, **HEALTH),
    _s("last_seen", lambda d: dt_util.parse_datetime(d["lastSeenAt"]) if d.get("lastSeenAt") else None, kind=Kind.TIMESTAMP, stat=None, **HEALTH),
]


async def async_setup_entry(hass: HomeAssistant, entry: HomeLabEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator, source = entry.runtime_data, entry.data[CONF_SOURCE]
    if source == ADSB:
        async_add_entities([AircraftSensor(coordinator, ADSB_SENSORS[0]), *(HomeLabSensor(coordinator, d) for d in [*ADSB_SENSORS[1:], *(FEEDER_SENSORS if entry.data.get(CONF_FR24) else [])])])
    elif source == WEATHER:
        async_add_entities([*(WeatherSensor(coordinator, d) for d in WEATHER_SENSORS), HomeLabSensor(coordinator, READ_AT)])
    elif source == GLOW:
        async_add_entities(HomeLabSensor(coordinator, d) for d in GLOW_SENSORS)
    elif isinstance(coordinator, TailwindCoordinator):
        with_token = "version" in coordinator.data
        async_add_entities(HomeLabSensor(coordinator, d) for d in [*TAILWIND_SENSORS, *(SERVER_SENSORS if with_token else [])])
        coordinator.each_board(lambda board: async_add_entities(HomeLabSensor(coordinator, d, board) for d in BOARD_SENSORS))


class HomeLabSensor(HomeLabEntity, SensorEntity):
    entity_description: HomeLabSensorDescription

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.source_data)

    @property
    def extra_state_attributes(self) -> Data | None:
        attrs = self.entity_description.attrs
        return attrs(self.source_data) if attrs else None


class AircraftSensor(HomeLabSensor):
    _unrecorded_attributes = frozenset(CARD)


class WeatherSensor(HomeLabSensor):
    """Unavailable once the station stops, rather than stuck on its last reading."""

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data["fresh"]
