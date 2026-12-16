"""Config flow: manual host, or found on the network by mDNS (anx-acgw-*)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import PillClient, PillError
from .const import CONF_ROOM_SENSOR, DEFAULT_PORT, DOMAIN


class NotAPill(Exception):
    """Something answered, but it is not a Pill."""


class PillConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._host: str | None = None
        self._port: int = DEFAULT_PORT
        self._ident: dict = {}

    async def _identify(self, host: str, port: int) -> dict:
        ident = await PillClient(async_get_clientsession(self.hass), host, port).identify()
        if ident.get("type") != "airnexus-pill" or not ident.get("mac"):
            raise NotAPill
        return ident

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input.get(CONF_PORT, DEFAULT_PORT)
            try:
                ident = await self._identify(host, port)
            except PillError:
                errors["base"] = "cannot_connect"
            except NotAPill:
                errors["base"] = "not_a_pill"
            else:
                await self.async_set_unique_id(format_mac(ident["mac"]))
                self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_PORT: port}, reload_on_update=False)
                return self.async_create_entry(
                    title=ident.get("name") or "AirNexus Pill", data={CONF_HOST: host, CONF_PORT: port}
                )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_HOST): str, vol.Optional(CONF_PORT, default=DEFAULT_PORT): int}
            ),
            errors=errors,
        )

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        host = str(discovery_info.ip_address)
        if discovery_info.ip_address.version != 4:
            return self.async_abort(reason="not_a_pill")
        port = discovery_info.port or DEFAULT_PORT
        try:
            ident = await self._identify(host, port)
        except (PillError, NotAPill):
            return self.async_abort(reason="not_a_pill")
        await self.async_set_unique_id(format_mac(ident["mac"]))
        self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_PORT: port}, reload_on_update=False)
        self._host, self._port, self._ident = host, port, ident
        self.context["title_placeholders"] = {"name": ident.get("name") or ident.get("host") or host}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title=self._ident.get("name") or "AirNexus Pill",
                data={CONF_HOST: self._host, CONF_PORT: self._port},
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={"name": self._ident.get("name") or "", "host": self._host or ""},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PillOptionsFlow()


class PillOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            opts = {k: v for k, v in self.config_entry.options.items() if k != CONF_ROOM_SENSOR}
            if user_input.get(CONF_ROOM_SENSOR):
                opts[CONF_ROOM_SENSOR] = user_input[CONF_ROOM_SENSOR]
            return self.async_create_entry(data=opts)
        current = self.config_entry.options.get(CONF_ROOM_SENSOR)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_ROOM_SENSOR, description={"suggested_value": current}
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="sensor", device_class="temperature")
                    )
                }
            ),
        )
