"""The gas meter: its form, the dated history it writes, and late or corrected readings."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.homelab.const import DOMAIN
from custom_components.homelab.glow import URL

NOW = datetime(2026, 7, 10, 14, 10, tzinfo=UTC)
FIRST = NOW.replace(minute=0) - timedelta(days=45)
LOGIN = {"email": "me@example.com", "password": "pw"}


class Glow:
    """Half an hour of gas is 0.5 kWh and 4p, up to `until`; None where `missing`."""

    def __init__(self, mock):
        self.until, self.missing, self.auths, self.tokens, self.spans, self.fail_before = NOW - timedelta(minutes=40), set(), 0, {f"t{n}" for n in range(99)}, [], None
        self.gas, self.cost, self.tariff = True, 4, {}
        mock.post(f"{URL}/auth", side_effect=self.auth)
        mock.get(re.compile(re.escape(URL) + "/(virtualentity|resource).*"), side_effect=self.get)

    def reply(self, method, url, status=200, json=None):
        return AiohttpClientMockResponse(method, url, status=status, json=json)

    async def auth(self, method, url, data):
        self.auths += 1
        ok = data["password"] == "pw"
        return self.reply(method, url, 200 if ok else 401, {"valid": True, "token": f"t{self.auths}"} if ok else {})

    async def get(self, method, url, data):
        path = url.path.split("/v0-1/")[1]
        if f"t{self.auths}" not in self.tokens:
            return self.reply(method, url, 401, {})
        if path == "virtualentity":
            return self.reply(method, url, json=[{"veId": "v1"}])
        if path.startswith("virtualentity"):
            gas = [{"resourceId": "aa-1", "classifier": "gas.consumption"}, {"resourceId": "aa-2", "classifier": "gas.consumption.cost"}]
            return self.reply(method, url, json={"resources": [{"resourceId": "e", "classifier": "electricity.consumption"}, *(gas if self.gas else [])]})
        if path.endswith("tariff"):
            return self.reply(method, url, json={"data": [{"currentRates": self.tariff}] if self.tariff else []})
        if path.endswith("catchup"):
            return self.reply(method, url, 500, {})
        t, end = (datetime.fromisoformat(url.query[k]).replace(tzinfo=UTC) for k in ("from", "to"))
        if self.fail_before and t < self.fail_before:
            return self.reply(method, url, 500, {})
        self.spans.append(end - t)
        rows, cost = [], "aa-2" in path
        while t <= end:
            rows.append([int(t.timestamp()), ((self.cost(t) if callable(self.cost) else self.cost) if cost else 0.5) if FIRST <= t < self.until and t not in self.missing else None])
            t += timedelta(minutes=30)
        return self.reply(method, url, json={"units": "pence" if cost else "kWh", "data": rows})


@pytest.fixture
async def glow(hass, aioclient_mock, freezer):
    freezer.move_to(NOW)
    await hass.config.async_set_time_zone("Europe/London")
    return Glow(aioclient_mock)


async def add(hass, login=LOGIN):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"next_step_id": "glow"})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], login)
    await settle(hass)
    return result


async def settle(hass):
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)


async def later(hass, freezer, by):
    freezer.tick(by)
    async_fire_time_changed(hass, dt_util.utcnow())
    await settle(hass)


async def rows(hass, kind="energy", period="day"):
    stat = f"homelab:gas_aa1_{kind}"
    found = await get_instance(hass).async_add_executor_job(statistics_during_period, hass, NOW - timedelta(days=100), None, {stat}, period, None, {"change", "sum", "state"})
    return {dt_util.as_local(dt_util.utc_from_timestamp(r["start"])): r for r in found.get(stat, [])}


async def test_history(hass, glow):
    assert (await add(hass))["type"] is FlowResultType.CREATE_ENTRY
    days = await rows(hass)
    by = {f"{d:%m-%d %H}": round(r["change"], 2) for d, r in days.items()}
    # Whole days run from local midnight, in summer time too.
    assert len(days) == 46 and by["07-09 00"] == 24 and by["06-01 00"] == 24
    assert by["07-10 00"] == 14.5  # 00:00 to 14:30 local
    assert {round(r["change"], 2) for d, r in (await rows(hass, "cost")).items() if f"{d:%m-%d}" == "07-09"} == {1.92}
    assert max(glow.spans) < timedelta(days=10)
    s = hass.states.get("sensor.gas_meter_gas_today")
    assert float(s.state) == 14.5 and s.attributes["use_statistic"] == "homelab:gas_aa1_energy" and "state_class" not in s.attributes
    assert hass.states.get("sensor.gas_meter_last_reading").state == "2026-07-10T13:30:00+00:00"


async def test_late_and_missing_readings(hass, glow, freezer):
    gap = NOW.replace(day=8, hour=10, minute=0)
    glow.missing = {gap, gap + timedelta(minutes=30), gap + timedelta(hours=1)}
    await add(hass)
    pick = lambda r, d: next(round(v["change"], 2) for k, v in r.items() if f"{k:%m-%d}" == d)  # noqa: E731
    assert pick(await rows(hass), "07-08") == 22.5
    arrived = hass.states.get("sensor.gas_meter_gas_today").attributes["arrived"]
    await later(hass, freezer, timedelta(minutes=31))
    assert hass.states.get("sensor.gas_meter_gas_today").attributes["arrived"] == arrived
    glow.missing, glow.until = set(), glow.until + timedelta(minutes=30)
    await later(hass, freezer, timedelta(minutes=31))
    got = await rows(hass)
    assert (pick(got, "07-08"), pick(got, "07-09"), pick(got, "07-10")) == (24, 24, 15)
    assert hass.states.get("sensor.gas_meter_gas_today").attributes["arrived"] > arrived
    hours = list((await rows(hass, period="hour")).values())
    total = 0
    for r in hours:
        total += r["state"]
        assert round(r["sum"], 4) == round(total, 4)


async def test_catches_up_after_time_away_and_new_sign_in(hass, glow, freezer):
    await add(hass)
    glow.tokens = {f"t{n}" for n in range(glow.auths + 1, 99)}
    glow.until += timedelta(days=25)
    await later(hass, freezer, timedelta(days=25))
    got = await rows(hass)
    assert len(got) == 71 and all(round(r["change"], 2) == 24 for r in list(got.values())[1:-1])


async def test_history_carries_on_after_a_failure(hass, glow, freezer):
    glow.fail_before = NOW - timedelta(days=30)
    await add(hass)
    part = len(await rows(hass))
    assert 15 < part < 40
    glow.fail_before = None
    await later(hass, freezer, timedelta(minutes=31))
    got = await rows(hass)
    assert len(got) == 46 and all(round(r["change"], 2) == 24 for r in list(got.values())[1:-1])
    asked = len(glow.spans)
    await later(hass, freezer, timedelta(minutes=31))
    assert len(glow.spans) - asked <= 4


async def test_form_errors(hass, glow):
    assert (await add(hass, {**LOGIN, "password": "no"}))["errors"] == {"password": "invalid_auth"}
    glow.gas = False
    assert (await add(hass))["errors"] == {"base": "no_gas"}


@pytest.mark.parametrize("password", ["pw", "old"])
async def test_copies_the_other_integrations_sign_in(hass, glow, password):
    MockConfigEntry(domain="hildebrandglow_dcc", data={"username": "me@example.com", "password": password}).add_to_hass(hass)
    step = hass.config_entries.flow.async_configure
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    flow = await step(flow["flow_id"], {"next_step_id": "glow"})
    assert (flow["type"], flow["step_id"]) == (FlowResultType.MENU, "glow_found")
    flow = await step(flow["flow_id"], {"next_step_id": "glow_copy"})
    if password == "old":
        assert (flow["step_id"], flow["errors"]) == ("glow", {"password": "invalid_auth"})
        flow = await step(flow["flow_id"], LOGIN)
    assert flow["type"] is FlowResultType.CREATE_ENTRY and flow["data"] == {"source": "glow", **LOGIN}
    await settle(hass)


async def test_can_enter_another_sign_in(hass, glow):
    MockConfigEntry(domain="hildebrandglow_dcc", data={"username": "a", "password": "b"}).add_to_hass(hass)
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    for choice in ("glow", "glow"):
        flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"next_step_id": choice})
    assert (flow["type"], flow["step_id"]) == (FlowResultType.FORM, "glow")


def on(found, day):
    return next((round(r["change"], 2) for d, r in found.items() if f"{d:%m-%d}" == day), None)


@pytest.mark.parametrize("cost", [None, 0])
async def test_works_out_missing_costs_once_there_is_a_price(hass, glow, freezer, cost):
    glow.cost = cost
    await add(hass)
    assert not on(await rows(hass, "cost"), "06-10") and not await rows(hass, "standing")
    glow.tariff = {"rate": "8", "standingCharge": 30}
    await later(hass, freezer, timedelta(minutes=31))
    costs, standing = await rows(hass, "cost"), await rows(hass, "standing")
    assert (on(costs, "07-09"), on(costs, "06-10")) == (1.92, 1.92)
    assert {round(r["change"], 2) for r in standing.values()} == {0.3} and len(standing) == 46
    assert float(hass.states.get("sensor.gas_meter_standing_charge").state) == 0.3
    assert float(hass.states.get("sensor.gas_meter_unit_rate").state) == 0.08


async def test_typed_prices(hass, glow):
    glow.cost = None
    await add(hass, {**LOGIN, "rate": 10, "standing": 25})
    assert (on(await rows(hass, "cost"), "07-09"), on(await rows(hass, "standing"), "07-09")) == (2.4, 0.25)


async def test_standing_charge_already_in_the_cost(hass, glow):
    glow.tariff = {"rate": 8, "standingCharge": 30}
    glow.cost = lambda t: 34 if dt_util.as_local(t).strftime("%H:%M") == "00:00" else 4
    await add(hass)
    assert on(await rows(hass, "cost"), "07-09") == 2.22 and not await rows(hass, "standing")
    assert hass.states.get("sensor.gas_meter_gas_today").attributes["standing_statistic"] is None
