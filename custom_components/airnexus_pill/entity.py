"""Base entity: one device per Pill, keyed on its MAC."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo, format_mac
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import PillCoordinator


class PillEntity(CoordinatorEntity[PillCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: PillCoordinator, key: str) -> None:
        super().__init__(coordinator)
        d = coordinator.data
        mac = format_mac(d["mac"])
        self._attr_unique_id = f"{mac}_{key}"
        brand = (d.get("unit") or {}).get("brand") or ""
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, mac)},
            connections={(CONNECTION_NETWORK_MAC, mac)},
            manufacturer="AirNexus",
            model=f"Pill ({brand})" if brand else "Pill",
            name=d.get("name") or "AirNexus Pill",
            sw_version=d.get("fw"),
        )

    @property
    def unit(self) -> dict:
        return self.coordinator.data.get("unit") or {}
