"""Polls /api/status."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PillClient, PillError
from .const import DOMAIN, SCAN_INTERVAL

MAX_MISSES = 2

_LOGGER = logging.getLogger(__name__)


class PillCoordinator(DataUpdateCoordinator[dict]):
    """Holds the latest status of one Pill."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: PillClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client
        self._misses = 0
        self.room_feed_on = False  # a Home Assistant sensor feeds the room temperature

    async def _async_update_data(self) -> dict:
        try:
            data = await self.client.status()
        except PillError as e:
            # The Pill's small web server drops the odd request; keep the last reading through a
            # couple of misses (about 30 s) before the entities go unavailable.
            self._misses += 1
            if self.data is not None and self._misses <= MAX_MISSES:
                _LOGGER.debug("%s: status missed (%d): %s", self.client.host, self._misses, e)
                return self.data
            raise UpdateFailed(str(e)) from e
        self._misses = 0
        return data
