"""Each source set up from its form, through to its sensors."""

from datetime import timedelta

import pytest
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.homelab.const import DOMAIN

from .fixtures import DAILY, DIAGNOSTICS, HEALTH, STATS, WEATHER, plane

HOST = "http://10.0.0.2:8080"
NOW = "2026-12-24T17:00:00+00:00"


@pytest.fixture(autouse=True)
def clock(freezer):
    freezer.move_to(NOW)
    return freezer


def serve(mock, adsb_now=None, weather=WEATHER):
    mock.clear_requests()
    mock.get(f"{HOST}/data/aircraft.json", json={"now": adsb_now or dt_util.utcnow().timestamp(), "aircraft": [plane(3), plane(90, t="B738")]})
    mock.get(f"{HOST}/data/stats.json", json=STATS)
    mock.get(f"{HOST}/rest/v1/rpc/weather_current", json=weather)
    mock.get(f"{HOST}/rest/v1/rpc/weather_daily?days=2", json=DAILY)
    mock.get(f"{HOST}/healthz", json=HEALTH)
    mock.get(f"{HOST}/api/diagnostics", json=DIAGNOSTICS)


async def add(hass, source, user_input):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert flow["type"] is FlowResultType.MENU
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"next_step_id": source})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], user_input)
    await hass.async_block_till_done()
    return result


async def later(hass, clock, **by):
    clock.tick(timedelta(**by))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_adsb(hass, aioclient_mock, clock):
    serve(aioclient_mock)
    result = await add(hass, "adsb", {"address": "10.0.0.2:8080/"})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["data"]["address"] == HOST
    s = hass.states.get("sensor.ads_b_receiver_aircraft")
    assert s.state == "2" and len(s.attributes["planes"]) == 2 and s.attributes["seen_today"] == 2 and len(s.attributes["hours"]) == 24
    assert hass.states.get("binary_sensor.ads_b_receiver_receiving").state == "on"
    assert hass.states.get("sensor.ads_b_receiver_furthest_today").attributes["flight"] == "TST90"
    assert hass.states.get("sensor.ads_b_receiver_range").attributes["unit_of_measurement"] == "nmi"
    units = [hass.states.get(f"sensor.ads_b_receiver_{k}").attributes["unit_of_measurement"] for k in ("closest", "highest", "fastest")]
    assert units == ["nmi", "ft", "kn"]
    # A receiver that keeps serving its last file isn't receiving.
    serve(aioclient_mock, adsb_now=dt_util.utcnow().timestamp())
    await later(hass, clock, minutes=3)
    assert hass.states.get("binary_sensor.ads_b_receiver_receiving").state == "off"
    # The day's log survives a reload.
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    serve(aioclient_mock)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.ads_b_receiver_seen_today").state == "2"
    # And it goes unavailable, not to zero, when it stops answering.
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{HOST}/data/aircraft.json", exc=TimeoutError())
    await later(hass, clock, seconds=20)
    assert hass.states.get("sensor.ads_b_receiver_aircraft").state == "unavailable"


async def test_adsb_in_a_folder_without_stats(hass, aioclient_mock):
    aioclient_mock.get(f"{HOST}/data/aircraft.json", status=404)
    aioclient_mock.get(f"{HOST}/tar1090/data/aircraft.json", json={"now": dt_util.utcnow().timestamp(), "aircraft": [plane(3)]})
    aioclient_mock.get(f"{HOST}/tar1090/data/stats.json", status=404)
    assert (await add(hass, "adsb", {"address": HOST}))["type"] is FlowResultType.CREATE_ENTRY
    assert hass.states.get("sensor.ads_b_receiver_aircraft").state == "1"
    assert hass.states.get("sensor.ads_b_receiver_signal").state == "unknown"


async def test_weather(hass, aioclient_mock, clock):
    serve(aioclient_mock)
    await add(hass, "weather", {"address": "10.0.0.2:8080", "key": "anon"})
    assert aioclient_mock.mock_calls[-1][3] == {"apikey": "anon"}
    get = lambda k: hass.states.get(f"sensor.weather_station_{k}").state  # noqa: E731
    assert [get(k) for k in ("temperature", "high_today", "low_today", "humidity", "pressure_trend", "rain_today", "strongest_gust_today")] == ["14.4", "14.5", "10.2", "79", "steady", "0.0", "36.0"]
    # No new reading for 20 minutes: say so rather than show an old temperature.
    await later(hass, clock, minutes=20)
    assert get("temperature") == "unavailable" and hass.states.get("binary_sensor.weather_station_reporting").state == "off"
    assert get("last_reading") == "2026-12-24T16:57:00+00:00"


async def test_weather_with_a_missing_sensor(hass, aioclient_mock):
    serve(aioclient_mock, weather={**WEATHER, "temperature_c": None, "wind_kmh": None})
    await add(hass, "weather", {"address": HOST})
    assert hass.states.get("sensor.weather_station_temperature").state == "unknown"
    assert hass.states.get("sensor.weather_station_high_today").state == "14.5"


async def test_tailwind(hass, aioclient_mock):
    serve(aioclient_mock)
    await add(hass, "tailwind", {"address": HOST})
    assert hass.states.get("sensor.tailwind_boards_online").state == "1"
    assert hass.states.get("binary_sensor.tailwind_kitchen_online") is None


async def test_tailwind_with_its_token(hass, aioclient_mock, clock):
    serve(aioclient_mock)
    aioclient_mock.get(f"{HOST}/api/v3/kitchen/preview", status=404)
    await add(hass, "tailwind", {"address": HOST, "key": "tok"})
    assert aioclient_mock.mock_calls[-1][3] == {"Authorization": "Bearer tok"}
    get = lambda k: hass.states.get(k).state  # noqa: E731
    assert [get(f"sensor.tailwind_{k}") for k in ("version", "boards_online", "boards")] == ["2026.12.24-7a43d95", "1", "2"]
    assert get("binary_sensor.tailwind_kitchen_online") == "on" and get("binary_sensor.tailwind_hall_online") == "off"
    assert [get(f"sensor.tailwind_kitchen_{k}") for k in ("cards", "firmware", "wi_fi_signal", "running_for")] == ["14", "2.2.0", "-61", "2.0"]
    assert get("sensor.tailwind_hall_cards") == "unknown"
    # One board goes and another arrives.
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{HOST}/api/diagnostics", json={**DIAGNOSTICS, "boards": [DIAGNOSTICS["boards"][0], {"slug": "loft", "name": "Loft", "online": True, "cards": 3}]})
    for board in ("kitchen", "loft"):
        aioclient_mock.get(f"{HOST}/api/v3/{board}/preview", status=404)
    await later(hass, clock, seconds=61)
    assert get("sensor.tailwind_loft_cards") == "3" and get("sensor.tailwind_hall_cards") == "unavailable"


async def test_tailwind_pictures(hass, aioclient_mock, clock, hass_client_no_auth):
    serve(aioclient_mock)
    first, second = b"\x89PNG one", b"\x89PNG two"
    url = f"{HOST}/api/v3/kitchen/preview"
    aioclient_mock.get(url, content=first)
    await add(hass, "tailwind", {"address": HOST, "key": "tok"})
    calls = [c for c in aioclient_mock.mock_calls if "/preview" in str(c[1])]
    # Only the board that is on, with the token in a header and never in the address.
    assert {str(c[1]) for c in calls} == {url} and calls[0][3] == {"Authorization": "Bearer tok"}
    state = hass.states.get("image.tailwind_kitchen_preview")
    assert state.state == NOW and "tok" not in state.attributes["entity_picture"].split("?")[0]
    assert hass.states.get("image.tailwind_hall_preview").state == "unavailable"
    client = await hass_client_no_auth()
    res = await client.get(state.attributes["entity_picture"])
    assert res.status == 200 and res.content_type == "image/png" and await res.read() == first
    # The same picture a minute later isn't a change; a new one is.
    await later(hass, clock, seconds=61)
    assert hass.states.get("image.tailwind_kitchen_preview").state == NOW
    serve(aioclient_mock)
    aioclient_mock.get(url, content=second)
    await later(hass, clock, seconds=61)
    state = hass.states.get("image.tailwind_kitchen_preview")
    assert state.state > NOW and await (await client.get(state.attributes["entity_picture"])).read() == second
    # No picture, or something that isn't one, leaves the rest working.
    for answer in ({"status": 401}, {"status": 404}, {"text": "<html>"}, {"exc": TimeoutError()}):
        serve(aioclient_mock)
        aioclient_mock.get(url, **answer)
        await later(hass, clock, seconds=61)
        assert hass.states.get("image.tailwind_kitchen_preview").state == "unavailable"
        assert hass.states.get("sensor.tailwind_kitchen_cards").state == "14"


@pytest.mark.parametrize(
    ("source", "data", "errors"),
    [
        ("tailwind", {"address": "10.0.0.8", "key": "wrong"}, {"key": "invalid_auth"}),
        ("tailwind", {"address": "10.0.0.9", "key": "tok"}, {"key": "too_old"}),
        ("adsb", {"address": "10.0.0.9"}, {"address": "cannot_connect"}),
        ("weather", {"address": "10.0.0.8"}, {"key": "invalid_auth"}),
    ],
)
async def test_form_errors(hass, aioclient_mock, source, data, errors):
    serve(aioclient_mock)
    aioclient_mock.get("http://10.0.0.9/data/aircraft.json", text="<html>")
    aioclient_mock.get("http://10.0.0.8/api/diagnostics", status=401)
    aioclient_mock.get("http://10.0.0.9/api/diagnostics", status=404)
    aioclient_mock.get("http://10.0.0.8/rest/v1/rpc/weather_current", status=401)
    result = await add(hass, source, data)
    assert result["type"] is FlowResultType.FORM and result["errors"] == errors


async def test_no_duplicates_and_a_new_address(hass, aioclient_mock):
    serve(aioclient_mock)
    await add(hass, "adsb", {"address": HOST})
    assert (await add(hass, "adsb", {"address": HOST}))["reason"] == "already_configured"
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    aioclient_mock.get("http://10.0.0.3/data/aircraft.json", json={"now": 1, "aircraft": []})
    aioclient_mock.get("http://10.0.0.3/data/stats.json", json={})
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"address": "10.0.0.3"})
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful" and entry.data["address"] == "http://10.0.0.3" and entry.state is ConfigEntryState.LOADED


async def test_refused_key_asks_again(hass, aioclient_mock):
    aioclient_mock.get(f"{HOST}/rest/v1/rpc/weather_current", status=401)
    entry = MockConfigEntry(domain=DOMAIN, data={"source": "weather", "address": HOST, "key": "old"}, unique_id=f"weather_{HOST}")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert [f["step_id"] for f in flows] == ["reauth_confirm"]
    serve(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], {"address": HOST, "key": "new"})
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful" and entry.data["key"] == "new"


async def test_weather_station_itself(hass, aioclient_mock):
    serve(aioclient_mock, weather={**WEATHER, "app_version": "1.0.0", "app_built_at": "2026-12-25T17:58:00Z", "uptime_s": 2241298, "app_uptime_s": 2, "wifi_signal_dbm": -89, "wifi_quality_pct": 30})
    await add(hass, "weather", {"address": HOST, "key": "anon"})
    get = lambda k: hass.states.get(f"sensor.weather_station_{k}").state  # noqa: E731
    assert (get("wi_fi_signal"), int(float(get("running_for"))), get("version")) == ("-89", 622, "1.0.0")


async def test_weather_station_that_says_nothing_of_itself(hass, aioclient_mock):
    serve(aioclient_mock)
    await add(hass, "weather", {"address": HOST, "key": "anon"})
    assert [hass.states.get(f"sensor.weather_station_{k}").state for k in ("wi_fi_signal", "running_for", "version")] == ["unknown"] * 3


async def test_fr24_feeder(hass, aioclient_mock, clock):
    serve(aioclient_mock)
    aioclient_mock.get("http://10.0.0.2:8754/monitor.json", json={"feed_status": "connected", "feed_num_ac_tracked": "2"})
    aioclient_mock.get("http://10.0.0.3:8754/monitor.json", json={"something": "else"})
    wrong = await add(hass, "adsb", {"address": HOST, "fr24": "10.0.0.3"})
    assert wrong["errors"] == {"fr24": "no_feeder"}
    # The port can be left out.
    assert (await add(hass, "adsb", {"address": HOST, "fr24": "10.0.0.2"}))["type"] is FlowResultType.CREATE_ENTRY
    assert hass.states.get("binary_sensor.ads_b_receiver_fr24_feeder").state == "on"
    assert hass.states.get("sensor.ads_b_receiver_fr24_aircraft").state == "2"
    assert hass.states.get("sensor.ads_b_receiver_gain").state == "42.1"
    assert hass.states.get("sensor.ads_b_receiver_aircraft").attributes["fr24"]["status"] == "connected"
    # The feeder stopping leaves the receiver alone.
    serve(aioclient_mock)
    aioclient_mock.get("http://10.0.0.2:8754/monitor.json", exc=TimeoutError())
    await later(hass, clock, seconds=20)
    assert hass.states.get("binary_sensor.ads_b_receiver_fr24_feeder").state == "off"
    assert hass.states.get("sensor.ads_b_receiver_aircraft").state == "2"


async def test_no_feeder_by_default(hass, aioclient_mock):
    serve(aioclient_mock)
    await add(hass, "adsb", {"address": HOST})
    assert hass.states.get("binary_sensor.ads_b_receiver_fr24_feeder") is None
    assert hass.states.get("sensor.ads_b_receiver_aircraft").attributes["fr24"] is None
