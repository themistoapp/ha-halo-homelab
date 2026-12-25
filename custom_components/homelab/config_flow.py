"""Add a source from a menu, and change its address or key later."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig, NumberSelectorMode, TextSelector, TextSelectorConfig, TextSelectorType

from .api import AdsbClient, Fr24Client, HomeLabAuthError, HomeLabError, HomeLabNotFound, TailwindClient, WeatherClient, base_url
from .const import ADSB, CONF_ADDRESS, CONF_EMAIL, CONF_FR24, CONF_KEY, CONF_PASSWORD, CONF_RATE, CONF_SOURCE, CONF_STANDING, DOMAIN, GLOW, SOURCES, TAILWIND, TITLES, WEATHER
from .glow import GlowClient

PENCE = NumberSelector(NumberSelectorConfig(min=0, max=1000, step="any", mode=NumberSelectorMode.BOX, unit_of_measurement="p"))
SECRET = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _schema(source: str) -> vol.Schema:
    if source == GLOW:
        return vol.Schema({vol.Required(CONF_EMAIL): TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL)), vol.Required(CONF_PASSWORD): SECRET, vol.Optional(CONF_RATE): PENCE, vol.Optional(CONF_STANDING): PENCE})
    fields: dict[Any, Any] = {vol.Required(CONF_ADDRESS): TextSelector()}
    if source == ADSB:
        fields[vol.Optional(CONF_FR24)] = TextSelector()
    else:
        fields[vol.Optional(CONF_KEY)] = SECRET
    return vol.Schema(fields)


class HomeLabConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1
    _offered = False

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=SOURCES)

    async def async_step_adsb(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._source_step("adsb", "adsb", user_input)

    async def async_step_weather(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._source_step("weather", "weather", user_input)

    async def async_step_tailwind(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._source_step("tailwind", "tailwind", user_input)

    async def async_step_glow(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None and not self._offered and self._other_glow():
            self._offered = True
            return await self.async_step_glow_found()
        return await self._source_step("glow", "glow", user_input)

    async def async_step_glow_found(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="glow_found", menu_options=["glow_copy", "glow"])

    async def async_step_glow_copy(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._source_step("glow", "glow", self._other_glow())

    def _other_glow(self) -> dict[str, str] | None:
        """The sign-in the Hildebrand Glow (DCC) integration already has. Only used if chosen."""
        for entry in self.hass.config_entries.async_entries("hildebrandglow_dcc"):
            if entry.data.get("username") and entry.data.get("password"):
                return {CONF_EMAIL: entry.data["username"], CONF_PASSWORD: entry.data["password"]}
        return None

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._source_step("reconfigure", self._get_reconfigure_entry().data[CONF_SOURCE], user_input)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._source_step("reauth_confirm", self._get_reauth_entry().data[CONF_SOURCE], user_input)

    async def _source_step(self, step_id: str, source: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry() if step_id == "reconfigure" else self._get_reauth_entry() if step_id == "reauth_confirm" else None
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_SOURCE: source, **{k: v for k, v in user_input.items() if v}}
            if source == GLOW:
                data[CONF_EMAIL] = data[CONF_EMAIL].strip()
            else:
                data[CONF_ADDRESS] = base_url(data[CONF_ADDRESS])
            if errors := await self._check(source, data):
                pass
            else:
                await self.async_set_unique_id(f"{source}_{data[CONF_EMAIL].lower() if source == GLOW else data[CONF_ADDRESS]}")
                if entry:
                    if self.unique_id != entry.unique_id:
                        self._abort_if_unique_id_configured()
                    return self.async_update_reload_and_abort(entry, unique_id=self.unique_id, data=data)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=TITLES[source], data=data)
        return self.async_show_form(
            step_id=step_id, errors=errors, data_schema=self.add_suggested_values_to_schema(_schema(source), user_input or (entry.data if entry else {})), description_placeholders={"source": TITLES[source]}
        )

    async def _check(self, source: str, data: dict[str, Any]) -> dict[str, str]:
        session = async_get_clientsession(self.hass)
        try:
            if source == GLOW:
                await GlowClient(session, data[CONF_EMAIL], data[CONF_PASSWORD]).find_gas()
            elif source == ADSB:
                await AdsbClient(session, data[CONF_ADDRESS]).aircraft()
                if data.get(CONF_FR24):
                    try:
                        await Fr24Client(session, data[CONF_FR24]).status()
                    except HomeLabError:
                        return {CONF_FR24: "no_feeder"}
            elif source == WEATHER:
                await WeatherClient(session, data[CONF_ADDRESS], data.get(CONF_KEY)).current()
            else:
                await TailwindClient(session, data[CONF_ADDRESS], data.get(CONF_KEY)).status()
        except HomeLabAuthError:
            return {{ADSB: "base", GLOW: CONF_PASSWORD}.get(source, CONF_KEY): "invalid_auth"}
        except HomeLabNotFound:
            if source == GLOW:
                return {"base": "no_gas"}
            # The address works without a token, so this Tailwind is too old to have the endpoint.
            return {CONF_KEY: "too_old"} if source == TAILWIND and data.get(CONF_KEY) else {CONF_ADDRESS: "cannot_connect"}
        except HomeLabError:
            return {"base": "glow_unreachable"} if source == GLOW else {CONF_ADDRESS: "cannot_connect"}
        return {}
