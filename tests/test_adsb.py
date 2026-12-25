"""Reading readsb's files, and the logbook."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from custom_components.homelab.adsb import Logbook, snapshot

from .fixtures import STATS, plane

LONDON = ZoneInfo("Europe/London")
AT = datetime(2026, 12, 24, 16, 20, tzinfo=LONDON)


def test_snapshot():
    far = plane(200, squawk="7700", flight="FAR99  ", dbFlags=1)
    s = snapshot({"now": 1.0, "aircraft": [*(plane(i) for i in range(50, 1, -1)), far, plane(1, alt_baro="ground", category="A7", t="H60"), {"hex": "~a", "seen": 3}, plane(9, seen=200)]}, STATS)
    assert (s["count"], s["with_position"]) == (52, 51)
    assert [p["flight"] for p in s["planes"]][:3] == ["FAR99", "TST1", "TST2"]
    assert len(s["planes"]) == 8
    assert len(s["radar"]) == 40
    assert (s["messages_per_second"], s["positions_per_second"], s["strong"]) == (400, 50.0, 2.5)
    assert (s["closest"]["flight"], s["military"], s["helicopters"], s["common_type"]) == ("TST1", 1, 1, "A320")
    assert s["highest"]["value"] == 7200
    assert [s[k] for k in ("peak", "gain", "ppm", "cpu", "dropped")] == [-2.1, 42.1, -1.3, 14.0, 1.0]


def test_empty_and_odd_data():
    s = snapshot({"aircraft": []}, {})
    assert s["count"] == 0 and s["closest"] is None and s["messages_per_second"] is None and s["planes"] == []
    assert [s[k] for k in ("peak", "gain", "ppm", "cpu", "dropped")] == [None] * 5
    s = snapshot({"now": 2, "aircraft": [{"hex": "abc", "seen": 1, "r_dst": 4, "track": None, "baro_rate": None}, "junk"]}, {"last1min": {"start": 5, "end": 5, "messages": 9}})
    assert s["count"] == 1 and s["planes"][0]["climb"] == 0 and s["radar"] == [] and s["messages_per_second"] is None


def test_logbook_days_hours_and_records():
    log = Logbook()
    log.add([plane(10), plane(30), {"hex": "~tis", "r_dst": 300, "type": "adsb_icao"}, plane(250, type="mlat")], AT)
    log.add([plane(10), plane(12, t="B738")], AT + timedelta(minutes=30))
    v = log.view(AT + timedelta(hours=1))
    assert v["seen_today"] == 4
    # An estimated position doesn't set a record, and nor does an address that isn't the aircraft's own.
    assert v["furthest_today"]["flight"] == "TST30"
    assert v["hours"][-2:] == [4, None]
    assert v["busiest_hour"] == "2026-12-24T16:00+00:00"
    assert v["new_types"] == []  # The first day says nothing.
    log = Logbook(log.save())
    tomorrow = AT + timedelta(days=1)
    log.add([plane(20, t="A388"), plane(20, t="A388")], tomorrow)
    v = log.view(tomorrow)
    assert (v["seen_today"], v["furthest_today"]["distance"], v["record"]["distance"], v["new_types"]) == (1, 20, 30, ["A388"])
    assert len(v["hours"]) == 24 and sum(1 for h in v["hours"] if h) == 1


def test_feeder_connection():
    log, on = Logbook(), {"feed_status": "connected", "feed_num_ac_tracked": "23"}
    first = log.feeder(on, AT)
    assert (first["status"], first["aircraft"], first["since"]) == ("connected", 23, int(AT.timestamp()))
    # One missed answer isn't a new connection, nor is a restart of Home Assistant.
    assert log.feeder(None, AT + timedelta(minutes=2)) == {"status": "no answer", "connected": False, "aircraft": None, "since": None}
    log = Logbook(log.save())
    assert log.feeder(on, AT + timedelta(minutes=5))["since"] == first["since"]
    # Being disconnected is, and so is a long silence.
    assert log.feeder({"feed_status": "disconnected"}, AT + timedelta(minutes=6))["status"] == "disconnected"
    again = AT + timedelta(minutes=7)
    assert log.feeder({"feed_status": "connected", "feed_num_ac_tracked": ""}, again) == {"status": "connected", "connected": True, "aircraft": None, "since": int(again.timestamp())}
    assert log.feeder(on, AT + timedelta(hours=2))["since"] == int((AT + timedelta(hours=2)).timestamp())
