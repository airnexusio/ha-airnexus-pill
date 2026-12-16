"""Sensors read from /api/status."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PillConfigEntry
from .coordinator import PillCoordinator
from .entity import PillEntity


def _path(*keys: str) -> Callable[[dict], Any]:
    def get(d: dict) -> Any:
        for k in keys:
            if not isinstance(d, dict):
                return None
            d = d.get(k)
        return d

    return get


@dataclass(frozen=True, kw_only=True)
class PillSensorDescription(SensorEntityDescription):
    value: Callable[[dict], Any]
    # Made only when this is true for the first status read (absent hardware, unsupported brand).
    exists: Callable[[dict], bool] = lambda d: True


def _temp(key: str, path: Callable[[dict], Any], **kw) -> PillSensorDescription:
    return PillSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value=path,
        **kw,
    )


def _has_role(role: str) -> Callable[[dict], bool]:
    return lambda d: any(i.get("role") == role for i in d.get("inputs") or [])


def _not_none(path: Callable[[dict], Any]) -> Callable[[dict], bool]:
    return lambda d: path(d) is not None


SENSORS: tuple[PillSensorDescription, ...] = (
    _temp("room_temperature", _path("unit", "room")),
    _temp("outdoor_temperature", _path("temps", "outdoor"), exists=_not_none(_path("temps", "outdoor"))),
    _temp("supply_air_temperature", _path("temps", "supply_air"), exists=_has_role("supply_air")),
    _temp("return_air_temperature", _path("temps", "return_air"), exists=_has_role("return_air")),
    _temp("remote_sensor_temperature", _path("temps", "remote_sensor"), exists=_has_role("remote_sensor")),
    _temp("coil_in_temperature", _path("temps", "coil_in"), exists=_has_role("coil_in")),
    _temp("coil_out_temperature", _path("temps", "coil_out"), exists=_has_role("coil_out")),
    _temp("unit_coil_temperature", _path("temps", "unit_coil"), exists=_not_none(_path("temps", "unit_coil"))),
    _temp(
        "control_temperature",
        _path("control", "temp"),
        exists=lambda d: (d.get("control") or {}).get("source") not in (None, "unit"),
    ),
    PillSensorDescription(
        key="compressor_frequency",
        translation_key="compressor_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        value=_path("unit", "compressor_hz"),
        exists=_not_none(_path("unit", "compressor_hz")),
    ),
    PillSensorDescription(
        key="power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value=_path("unit", "power_w"),
        exists=_not_none(_path("unit", "power_w")),
    ),
    PillSensorDescription(
        key="energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value=_path("unit", "energy_kwh"),
        exists=_not_none(_path("unit", "energy_kwh")),
    ),
    PillSensorDescription(
        key="current",
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        state_class=SensorStateClass.MEASUREMENT,
        value=_path("ct", "amps"),
        exists=lambda d: bool((d.get("ct") or {}).get("fitted")),
    ),
    PillSensorDescription(
        key="runtime",
        translation_key="runtime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value=_path("unit", "runtime_h"),
        exists=_not_none(_path("unit", "runtime_h")),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    PillSensorDescription(
        key="error_code",
        translation_key="error_code",
        value=lambda d: (_path("unit", "error", "code")(d)),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    PillSensorDescription(
        key="wifi_signal",
        translation_key="wifi_signal",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        value=_path("rssi"),
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    PillSensorDescription(
        key="supply_voltage",
        translation_key="supply_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement="V",
        state_class=SensorStateClass.MEASUREMENT,
        value=_path("board", "vsup"),
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: PillConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    added: set[str] = set()

    @callback
    def add_new() -> None:
        # Values such as outdoor temperature or power read null while the unit link is down (AC
        # isolated, Pill just restarted): add those sensors when they first show up.
        new = [d for d in SENSORS if d.key not in added and d.exists(c.data)]
        added.update(d.key for d in new)
        if new:
            async_add_entities(PillSensor(c, d) for d in new)

    add_new()
    entry.async_on_unload(c.async_add_listener(add_new))


class PillSensor(PillEntity, SensorEntity):
    entity_description: PillSensorDescription

    def __init__(self, coordinator: PillCoordinator, desc: PillSensorDescription) -> None:
        super().__init__(coordinator, desc.key)
        self.entity_description = desc

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.coordinator.data)
