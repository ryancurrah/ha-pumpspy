"""Diagnostics with account details removed."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import PumpSpyConfigEntry

REDACT = {"deviceid", "uid", "lid", "sku", "user_nickname", "user_image"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PumpSpyConfigEntry
) -> dict[str, Any]:
    """Return what PumpSpy reported, without the account or device ids."""
    return {
        "devices": [
            {
                "type_id": c.device.type_id,
                "type_name": c.device.type_name,
                "last_update_success": c.last_update_success,
                "last_read": c.last_read.isoformat() if c.last_read else None,
                "current": async_redact_data(c.data.current, REDACT)
                if c.data
                else None,
                "recent_main_days": async_redact_data(c.data.main_days[:7], REDACT)
                if c.data
                else None,
                "recent_backup_days": async_redact_data(c.data.backup_days[:7], REDACT)
                if c.data
                else None,
            }
            for c in entry.runtime_data
        ]
    }
