"""Climate entity for the split behind the Pill."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from . import PillConfigEntry
from .api import PillError
from .const import FAN_MODES, MAX_TEMP, MIN_TEMP, TEMP_STEP, VANE_MODES, WIDE_VANE_MODES
from .entity import PillEntity

PILL_TO_HVAC = {
    "heat": HVACMode.HEAT,
    "cool": HVACMode.COOL,
    "dry": HVACMode.DRY,
    "fan": HVACMode.FAN_ONLY,
    "auto": HVACMode.HEAT_COOL,
}
HVAC_TO_PILL = {v: k for k, v in PILL_TO_HVAC.items()}

# Seconds to wait after a command before re-reading: the Pill queues it to the unit.
REFRESH_AFTER_SET = 3


async def async_setup_entry(
    hass: HomeAssistant, entry: PillConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([PillClimate(entry.runtime_data)])


class PillClimate(PillEntity, ClimateEntity):
    _attr_name = None
    _attr_translation_key = "pill"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = MIN_TEMP
    _attr_max_temp = MAX_TEMP
    _attr_target_temperature_step = TEMP_STEP
    _attr_hvac_modes = [HVACMode.OFF, *PILL_TO_HVAC.values()]
    _attr_fan_modes = FAN_MODES
    _attr_swing_modes = VANE_MODES
    _attr_swing_horizontal_modes = WIDE_VANE_MODES
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.SWING_MODE
        | ClimateEntityFeature.SWING_HORIZONTAL_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "climate")
        self._cancel_refresh = None

    @property
    def available(self) -> bool:
        return super().available and bool(self.unit.get("link_up"))

    @property
    def hvac_mode(self) -> HVACMode | None:
        u = self.unit
        if not u.get("power"):
            return HVACMode.OFF
        return PILL_TO_HVAC.get(u.get("mode"))

    @property
    def hvac_action(self) -> HVACAction | None:
        u = self.unit
        if not u.get("power"):
            return HVACAction.OFF
        mode = (u.get("actual") or {}).get("mode") or u.get("mode")
        if mode == "fan":
            return HVACAction.FAN
        if mode == "dry":
            return HVACAction.DRYING
        hz = u.get("compressor_hz")
        # compressor_hz is 0 on brands that do not report it (Intesis), so "operating" counts too.
        running = bool(u.get("operating")) or (isinstance(hz, (int, float)) and hz > 0)
        if not running:
            return HVACAction.IDLE
        if mode == "heat":
            return HVACAction.HEATING
        if mode == "cool":
            return HVACAction.COOLING
        # Auto: which way the unit is working, from the supply air against the room.
        supply = (self.coordinator.data.get("temps") or {}).get("supply_air")
        room = self.native_current_temperature
        if isinstance(supply, (int, float)) and isinstance(room, (int, float)):
            return HVACAction.HEATING if supply > room else HVACAction.COOLING
        return None

    @property
    def native_current_temperature(self) -> float | None:
        # The control source (room sensor, mesh sensor, HA sensor) when there is one; unit.room
        # can be the corrected value the Pill feeds the unit, not the real room.
        t = (self.coordinator.data.get("control") or {}).get("temp")
        if isinstance(t, (int, float)):
            return t
        return self.unit.get("room")

    @property
    def native_target_temperature(self) -> float | None:
        return self.unit.get("setpoint")

    @property
    def fan_mode(self) -> str | None:
        return self.unit.get("fan")

    @property
    def swing_mode(self) -> str | None:
        return self.unit.get("vane")

    @property
    def swing_horizontal_mode(self) -> str | None:
        return self.unit.get("wide_vane")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self.coordinator.data
        return {
            "control_source": (d.get("control") or {}).get("source"),
            "method_state": (d.get("method") or {}).get("state"),
        }

    async def _send(self, **fields: Any) -> None:
        try:
            await self.coordinator.client.set(**fields)
        except PillError as e:
            raise HomeAssistantError(f"AirNexus Pill refused the change: {e}") from e
        # Show the change now; the next read after the unit took it confirms it.
        self.coordinator.data.setdefault("unit", {}).update(fields)
        self.coordinator.async_update_listeners()
        if self._cancel_refresh:
            self._cancel_refresh()
        self._cancel_refresh = async_call_later(self.hass, REFRESH_AFTER_SET, self._refresh_later)

    @callback
    def _refresh_later(self, _now) -> None:
        self._cancel_refresh = None
        self.hass.async_create_task(self.coordinator.async_request_refresh())

    async def async_will_remove_from_hass(self) -> None:
        if self._cancel_refresh:
            self._cancel_refresh()
            self._cancel_refresh = None

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self._send(power=False)
        else:
            await self._send(power=True, mode=HVAC_TO_PILL[hvac_mode])

    async def async_turn_on(self) -> None:
        await self._send(power=True)

    async def async_turn_off(self) -> None:
        await self._send(power=False)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        fields: dict[str, Any] = {}
        if (t := kwargs.get(ATTR_TEMPERATURE)) is not None:
            fields["setpoint"] = round(float(t) * 2) / 2
        if (m := kwargs.get(ATTR_HVAC_MODE)) is not None:
            if m == HVACMode.OFF:
                fields["power"] = False
            else:
                fields["power"] = True
                fields["mode"] = HVAC_TO_PILL[m]
        if fields:
            await self._send(**fields)

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        await self._send(fan=fan_mode)

    async def async_set_swing_mode(self, swing_mode: str) -> None:
        await self._send(vane=swing_mode)

    async def async_set_swing_horizontal_mode(self, swing_horizontal_mode: str) -> None:
        await self._send(wide_vane=swing_horizontal_mode)
