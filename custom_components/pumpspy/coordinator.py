"""Polling for one PumpSpy monitor."""

from __future__ import annotations

from datetime import datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    PumpSpyAuthError,
    PumpSpyClient,
    PumpSpyData,
    PumpSpyDevice,
    PumpSpyError,
)
from .const import DOMAIN, LOGGER, OUTAGE_GRACE, UPDATE_INTERVAL

type PumpSpyConfigEntry = ConfigEntry[list[PumpSpyCoordinator]]


class PumpSpyCoordinator(DataUpdateCoordinator[PumpSpyData]):
    """Read one monitor every few minutes."""

    config_entry: PumpSpyConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: PumpSpyConfigEntry,
        client: PumpSpyClient,
        device: PumpSpyDevice,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {device.type_name}",
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.device = device
        self.last_read: datetime | None = None

    async def _async_update_data(self) -> PumpSpyData:
        """Read the monitor, riding out short outages with the last readings."""
        try:
            data = await self.client.async_get_data(self.device)
        except PumpSpyAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except PumpSpyError as err:
            if self.last_read and dt_util.utcnow() - self.last_read < OUTAGE_GRACE:
                LOGGER.debug("Keeping the last readings: %s", err)
                return self.data
            raise UpdateFailed(str(err)) from err
        self.last_read = dt_util.utcnow()
        return data
