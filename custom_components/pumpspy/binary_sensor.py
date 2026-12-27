"""PumpSpy alerts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PumpSpyConfigEntry
from .entity import PumpSpyEntity, add_when_ready


@dataclass(frozen=True, kw_only=True)
class PumpSpyAlertDescription(BinarySensorEntityDescription):
    """An alert that PumpSpy reports as a state and a message."""

    # PumpSpy reports 1 for a problem, except for the battery where 1 means OK.
    inverted: bool = False


def _problem(key: str, inverted: bool = False) -> PumpSpyAlertDescription:
    return PumpSpyAlertDescription(
        key=key,
        translation_key=key,
        device_class=BinarySensorDeviceClass.PROBLEM,
        inverted=inverted,
    )


ALERTS = (
    PumpSpyAlertDescription(
        key="connected",
        translation_key="connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    _problem("high_water_alert"),
    _problem("ac_power_loss"),
    _problem("excessive_current"),
    _problem("excessive_run_time"),
    _problem("primary_pump_failure"),
    _problem("battery_charge_level", inverted=True),
    _problem("backup_excessive_current"),
    _problem("backup_excessive_run_time"),
    _problem("backup_pump_failure"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PumpSpyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the alerts each monitor reports."""
    add_when_ready(
        entry,
        async_add_entities,
        lambda coordinator: [
            PumpSpyAlert(coordinator, description)
            for description in ALERTS
            if isinstance(coordinator.data.current.get(description.key), dict)
        ],
    )


class PumpSpyAlert(PumpSpyEntity, BinarySensorEntity):
    """A PumpSpy alert."""

    entity_description: PumpSpyAlertDescription

    @property
    def _alert(self) -> dict[str, Any]:
        value = self.coordinator.data.current.get(self.entity_description.key)
        return value if isinstance(value, dict) else {}

    @property
    def is_on(self) -> bool | None:
        """Return whether the alert is active."""
        state = self._alert.get("state")
        if state is None:
            return None
        return bool(state) != self.entity_description.inverted

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return PumpSpy's own wording."""
        return {"message": self._alert.get("message")}
