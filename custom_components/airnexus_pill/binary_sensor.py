"""Binary sensors: fault, running, unit link."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PillConfigEntry
from .coordinator import PillCoordinator
from .entity import PillEntity


@dataclass(frozen=True, kw_only=True)
class PillBinaryDescription(BinarySensorEntityDescription):
    value: Callable[[dict], bool | None]


def _unit(d: dict) -> dict:
    return d.get("unit") or {}


BINARY: tuple[PillBinaryDescription, ...] = (
    PillBinaryDescription(
        key="fault",
        translation_key="fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value=lambda d: bool((_unit(d).get("error") or {}).get("fault")),
    ),
    PillBinaryDescription(
        key="running",
        translation_key="running",
        device_class=BinarySensorDeviceClass.RUNNING,
        value=lambda d: _unit(d).get("operating"),
    ),
    PillBinaryDescription(
        key="unit_link",
        translation_key="unit_link",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda d: _unit(d).get("link_up"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: PillConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities(PillBinary(c, desc) for desc in BINARY)


class PillBinary(PillEntity, BinarySensorEntity):
    entity_description: PillBinaryDescription

    def __init__(self, coordinator: PillCoordinator, desc: PillBinaryDescription) -> None:
        super().__init__(coordinator, desc.key)
        self.entity_description = desc

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value(self.coordinator.data)
