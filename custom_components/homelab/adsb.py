"""Turns readsb's files into figures, and remembers what a receiver has heard."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

URGENT = {"7500", "7600", "7700"}
HOUR = 3600
# A feeder that misses a reading or two, or a restart of Home Assistant, is still the same connection.
FEEDER_GAP = 600


def _num(value: Any) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _name(a: dict[str, Any]) -> str:
    return str(a.get("flight") or "").strip() or str(a.get("r") or "") or str(a.get("hex") or "").upper()


def _best(planes: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    found = [a for a in planes if _num(a.get(key)) is not None]
    if not found:
        return None
    top = max(found, key=lambda a: a[key])
    return {"value": top[key], "flight": _name(top), "type": top.get("t")}


def _direct(a: dict[str, Any]) -> bool:
    """Heard by this receiver itself, with the position the aircraft sent, so its distance is real."""
    return str(a.get("type", "")).startswith("adsb") and not a.get("mlat")


def snapshot(aircraft: dict[str, Any], stats: dict[str, Any]) -> dict[str, Any]:
    heard = [a for a in aircraft["aircraft"] if isinstance(a, dict) and (_num(a.get("seen")) or 0) < 60]
    located = sorted((a for a in heard if _num(a.get("r_dst")) is not None), key=lambda a: a["r_dst"])
    urgent = [a for a in located if a.get("squawk") in URGENT]
    listed = (urgent + [a for a in located if a not in urgent])[:8]

    minute = stats.get("last1min") or {}
    seconds = (_num(minute.get("end")) or 0) - (_num(minute.get("start")) or 0)
    local = minute.get("local") or {}
    messages = _num(minute.get("messages_valid", minute.get("messages")))
    accepted = sum(n for n in local.get("accepted") or [] if _num(n) is not None)
    strong = _num(local.get("strong_signals"))
    types = Counter(a["t"] for a in heard if a.get("t"))

    def per_second(count: float | None, places: int) -> float | None:
        return round(count / seconds, places) if count is not None and seconds > 0 else None

    def reach(period: str) -> float | None:
        metres = _num((stats.get(period) or {}).get("max_distance"))
        return metres or None

    # Every part of readsb's processor time over the last minute, in milliseconds.
    busy = [n for n in (minute.get("cpu") or {}).values() if _num(n) is not None]
    samples = (stats.get("last15min") or {}).get("local") or {}
    lost = [n for n in (_num(samples.get("samples_dropped")), _num(samples.get("samples_lost"))) if n is not None]
    total = (_num(samples.get("samples_processed")) or 0) + sum(lost)

    return {
        "heard": heard,
        "count": len(heard),
        "receiver_now": int(_num(aircraft.get("now")) or 0),
        "with_position": sum(1 for a in heard if _num(a.get("lat")) is not None),
        "messages_per_second": per_second(messages, 0),
        "positions_per_second": per_second(_num(minute.get("position_count_total")), 1),
        "range": reach("last15min"),
        "range_best": reach("total"),
        "signal": _num(local.get("signal")),
        "noise": _num(local.get("noise")),
        "strong": round(100 * strong / accepted, 1) if strong is not None and accepted else None,
        "peak": _num(local.get("peak_signal")),
        "gain": _num(stats.get("gain_db")),
        "ppm": _num(stats.get("estimated_ppm")),
        "cpu": round(sum(busy) / seconds / 10, 1) if busy and seconds > 0 else None,
        "dropped": round(100 * sum(lost) / total, 2) if lost and total else None,
        "since": _num((stats.get("total") or {}).get("start")) or None,
        "closest": {"value": located[0]["r_dst"], "flight": _name(located[0]), "type": located[0].get("t")} if located else None,
        "highest": _best(heard, "alt_baro"),
        "fastest": _best(heard, "gs"),
        "military": sum(1 for a in heard if (_num(a.get("dbFlags")) or 0) and int(a["dbFlags"]) & 1),
        "helicopters": sum(1 for a in heard if a.get("category") == "A7"),
        "common_type": types.most_common(1)[0][0] if types else None,
        "planes": [
            {
                "hex": a.get("hex", ""), "flight": str(a.get("flight") or "").strip(), "reg": a.get("r", ""), "type": a.get("t", ""),
                "alt": a.get("alt_baro"), "climb": _num(a.get("baro_rate")) or 0, "speed": _num(a.get("gs")), "track": _num(a.get("track")),
                "distance": a["r_dst"], "bearing": _num(a.get("r_dir")) or 0, "emergency": a.get("emergency", "none"), "squawk": a.get("squawk", ""),
            }
            for a in listed
        ],
        "radar": [
            [round(a["r_dst"], 1), round(a["r_dir"]), round(a["track"]) if _num(a.get("track")) is not None else -1]
            for a in located[:40] if _num(a.get("r_dir")) is not None
        ],
    }


class Logbook:
    """Aircraft seen today, each hour's count, the furthest, and every type ever heard. Saved as plain JSON."""

    def __init__(self, saved: dict[str, Any] | None = None) -> None:
        s = saved or {}
        self.day: str = s.get("day", "")
        self.seen: set[str] = set(s.get("seen", []))
        self.hour: int = s.get("hour", 0)
        self.hour_seen: set[str] = set(s.get("hour_seen", []))
        self.hours: dict[int, int] = {int(k): v for k, v in s.get("hours", {}).items()}
        self.furthest: dict[str, Any] | None = s.get("furthest")
        self.record: dict[str, Any] | None = s.get("record")
        self.types: set[str] = set(s.get("types", []))
        self.new_types: list[str] = s.get("new_types", [])
        self.started: str = s.get("started", "")
        self.feeder_since: int = s.get("feeder_since", 0)
        self.feeder_at: int = s.get("feeder_at", 0)

    def save(self) -> dict[str, Any]:
        return {
            "day": self.day, "seen": sorted(self.seen), "hour": self.hour, "hour_seen": sorted(self.hour_seen), "hours": {str(k): v for k, v in self.hours.items()},
            "furthest": self.furthest, "record": self.record, "types": sorted(self.types), "new_types": self.new_types, "started": self.started,
            "feeder_since": self.feeder_since, "feeder_at": self.feeder_at,
        }

    def add(self, heard: list[dict[str, Any]], now: datetime) -> None:
        """`now` is local, so a day is the household's own."""
        day, hour = now.date().isoformat(), int(now.timestamp()) // HOUR * HOUR
        self.started = self.started or day
        if day != self.day:
            self.day, self.seen, self.furthest, self.new_types = day, set(), None, []
        if hour != self.hour:
            self.hour, self.hour_seen = hour, set()
            self.hours = {h: n for h, n in self.hours.items() if h > hour - 24 * HOUR}
        # Addresses starting with ~ aren't an aircraft's own.
        real = [a for a in heard if a.get("hex") and not str(a["hex"]).startswith("~")]
        ids = {a["hex"] for a in real}
        self.seen |= ids
        self.hour_seen |= ids
        self.hours[hour] = len(self.hour_seen)
        for a in real:
            distance = _num(a.get("r_dst"))
            if distance is not None and _direct(a):
                hit = {"distance": distance, "flight": _name(a), "type": a.get("t"), "at": now.isoformat(timespec="seconds")}
                if not self.furthest or distance > self.furthest["distance"]:
                    self.furthest = hit
                if not self.record or distance > self.record["distance"]:
                    self.record = hit
            kind = a.get("t")
            if kind and kind not in self.types:
                self.types.add(kind)
                # On the first day everything is new, which says nothing.
                if day != self.started:
                    self.new_types.append(kind)

    def feeder(self, answer: dict[str, Any] | None, now: datetime) -> dict[str, Any]:
        """The FR24 feeder's state, and since when it has been seen connected. `answer` is None when it didn't give one."""
        at = int(now.timestamp())
        connected = bool(answer) and answer.get("feed_status") == "connected"
        if connected:
            if not self.feeder_since or at - self.feeder_at > FEEDER_GAP:
                self.feeder_since = at
            self.feeder_at = at
        elif answer:
            self.feeder_since = 0
        try:
            tracked = int(answer["feed_num_ac_tracked"]) if connected else None
        except (KeyError, TypeError, ValueError):
            tracked = None
        return {
            "status": "connected" if connected else "disconnected" if answer else "no answer", "connected": connected,
            "aircraft": tracked, "since": self.feeder_since if connected else None,
        }

    def view(self, now: datetime) -> dict[str, Any]:
        hour = int(now.timestamp()) // HOUR * HOUR
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        today = {h: n for h, n in self.hours.items() if h >= midnight and n}
        busiest = max(today, key=lambda h: today[h]) if today else None
        return {
            "seen_today": len(self.seen),
            # Oldest first, ending with this hour; None where nothing was recorded.
            "hours": [self.hours.get(hour - i * HOUR) for i in range(23, -1, -1)],
            "busiest_hour": (now - timedelta(seconds=now.timestamp() - busiest)).isoformat(timespec="minutes") if busiest is not None else None,
            "furthest_today": self.furthest,
            "record": self.record,
            "new_types": self.new_types,
        }
