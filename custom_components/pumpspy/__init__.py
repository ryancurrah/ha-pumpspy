"""The PumpSpy integration."""

from __future__ import annotations

import asyncio

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry

from .api import PumpSpyAuthError, PumpSpyClient, PumpSpyError
from .const import DOMAIN
from .coordinator import PumpSpyConfigEntry, PumpSpyCoordinator

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: PumpSpyConfigEntry) -> bool:
    """Set up a PumpSpy account."""
    client = PumpSpyClient(
        async_get_clientsession(hass),
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    try:
        devices = await client.async_get_devices()
    except PumpSpyAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except PumpSpyError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinators = [
        PumpSpyCoordinator(hass, entry, client, device) for device in devices
    ]
    await asyncio.gather(*(c.async_refresh() for c in coordinators))
    # One silent monitor must not hold back the others; it is added once it answers.
    if not any(c.last_update_success for c in coordinators):
        raise ConfigEntryNotReady("PumpSpy returned no readings")

    entry.runtime_data = coordinators
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PumpSpyConfigEntry) -> bool:
    """Unload a PumpSpy account."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: PumpSpyConfigEntry, device_entry: DeviceEntry
) -> bool:
    """Let a monitor be deleted once it is no longer on the account."""
    current = {(DOMAIN, c.device.id) for c in entry.runtime_data}
    return current.isdisjoint(device_entry.identifiers)
