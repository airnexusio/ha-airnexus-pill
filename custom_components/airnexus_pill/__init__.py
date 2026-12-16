"""AirNexus Pill: local control of a split system through its Pill."""

from __future__ import annotations

import asyncio
import logging
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, STATE_UNAVAILABLE, STATE_UNKNOWN, Platform, UnitOfTemperature
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.util.unit_conversion import TemperatureConverter

from .api import PillClient, PillError, PillHTTPError
from .const import CONF_PREV_CONTROL, CONF_ROOM_SENSOR, DEFAULT_PORT, REMOTE_TEMP_INTERVAL
from .coordinator import PillCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.CLIMATE, Platform.SENSOR, Platform.BINARY_SENSOR]

type PillConfigEntry = ConfigEntry[PillCoordinator]


def _client(hass: HomeAssistant, entry: ConfigEntry) -> PillClient:
    return PillClient(async_get_clientsession(hass), entry.data[CONF_HOST], entry.data.get(CONF_PORT, DEFAULT_PORT))


async def async_setup_entry(hass: HomeAssistant, entry: PillConfigEntry) -> bool:
    coordinator = PillCoordinator(hass, entry, _client(hass, entry))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    if entry.options.get(CONF_ROOM_SENSOR):
        # Switch the control source first so the platforms see it on their first read.
        if await _take_control(hass, entry, coordinator):
            await coordinator.async_refresh()
    elif entry.options.get(CONF_PREV_CONTROL):
        # The sensor was cleared while this entry was not loaded: hand control back now.
        await _release_control(hass, entry, coordinator.client)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _start_room_feed(hass, entry, coordinator)
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PillConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Integration deleted: give the Pill back the control source it had before (best effort)."""
    if entry.options.get(CONF_PREV_CONTROL):
        await _release_control(hass, entry, _client(hass, entry), update=False)


async def _options_updated(hass: HomeAssistant, entry: PillConfigEntry) -> None:
    coordinator: PillCoordinator = entry.runtime_data
    if not entry.options.get(CONF_ROOM_SENSOR):
        if coordinator.room_feed_on:
            try:
                await coordinator.client.remote_temp(None)
            except PillError:
                pass
        if entry.options.get(CONF_PREV_CONTROL) and await _release_control(hass, entry, coordinator.client):
            return  # the options changed again (prev_control dropped); that pass reloads
    await hass.config_entries.async_reload(entry.entry_id)


async def _take_control(hass: HomeAssistant, entry: ConfigEntry, coordinator: PillCoordinator) -> bool:
    """Make the Pill follow the temperature we send (control source "controller")."""
    control = (coordinator.data.get("control") or {}).get("source")
    if control == "controller":
        return False
    try:
        await coordinator.client.set_config({"control": "controller"})
    except PillError as e:
        _LOGGER.warning("%s: could not set control source to controller: %s", coordinator.client.host, e)
        return False
    if not entry.options.get(CONF_PREV_CONTROL):
        hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_PREV_CONTROL: control or "unit"})
    _LOGGER.info("%s: control source %s -> controller", coordinator.client.host, control)
    return True


async def _release_control(hass: HomeAssistant, entry: ConfigEntry, client: PillClient, update: bool = True) -> bool:
    """Hand control back to the source the Pill had before. Keeps prev_control on failure for a retry."""
    prev = entry.options[CONF_PREV_CONTROL]
    try:
        await client.set_config({"control": prev})
    except PillError as e:
        _LOGGER.warning("%s: could not restore control source %s (will retry): %s", client.host, prev, e)
        return False
    _LOGGER.info("%s: control source back to %s", client.host, prev)
    if update:
        hass.config_entries.async_update_entry(
            entry, options={k: v for k, v in entry.options.items() if k != CONF_PREV_CONTROL}
        )
    return True


def _celsius(state: State | None) -> float | None:
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
        return None
    try:
        v = float(state.state)
    except ValueError:
        return None
    unit = state.attributes.get("unit_of_measurement")
    if unit and unit != UnitOfTemperature.CELSIUS:
        try:
            v = TemperatureConverter.convert(v, unit, UnitOfTemperature.CELSIUS)
        except Exception:  # noqa: BLE001 - unknown unit: do not feed it
            return None
    return round(v, 1)


def _start_room_feed(hass: HomeAssistant, entry: PillConfigEntry, coordinator: PillCoordinator) -> None:
    """Feed a Home Assistant temperature sensor to the Pill as its room temperature.

    The Pill uses it only with control source "controller" and drops a value older than 10 min,
    so it is sent on every change and again every minute.
    """
    sensor = entry.options.get(CONF_ROOM_SENSOR)
    if not sensor:
        return
    coordinator.room_feed_on = True
    client = coordinator.client
    lock = asyncio.Lock()
    last = {"v": None, "at": 0.0}

    async def push() -> None:
        v = _celsius(hass.states.get(sensor))
        if v is None or not 8 <= v <= 39:
            return
        async with lock:
            if v == last["v"] and time.monotonic() - last["at"] < REMOTE_TEMP_INTERVAL.total_seconds() - 5:
                return
            try:
                await client.remote_temp(v)
            except PillHTTPError as e:
                # Most likely the control source was changed on the Pill (app, Bluetooth): take it again.
                _LOGGER.debug("%s: room temperature refused (%s); taking control again", client.host, e)
                if await _take_control(hass, entry, coordinator):
                    try:
                        await client.remote_temp(v)
                    except PillError:
                        return
                else:
                    return
            except PillError as e:
                _LOGGER.debug("%s: room temperature not sent: %s", client.host, e)
                return
            changed_value = v != last["v"]
            last["v"], last["at"] = v, time.monotonic()
        if changed_value:
            await coordinator.async_request_refresh()  # show the new control temperature now

    def run() -> None:
        entry.async_create_background_task(hass, push(), f"airnexus_pill room temperature {client.host}")

    @callback
    def changed(event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if old is not None and new is not None and old.state == new.state:
            return  # attribute-only change
        run()

    entry.async_on_unload(async_track_state_change_event(hass, [sensor], changed))
    entry.async_on_unload(async_track_time_interval(hass, lambda _now: run(), REMOTE_TEMP_INTERVAL))
    run()
