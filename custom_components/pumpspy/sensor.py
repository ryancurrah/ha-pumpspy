"""PumpSpy readings."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import PumpSpyData, period_start, total_since
from .coordinator import PumpSpyConfigEntry, PumpSpyCoordinator
from .entity import PumpSpyEntity, add_when_ready

type Value = datetime | float | int | None


def _time(key: str) -> Callable[[PumpSpyCoordinator], Value]:
    """Read a millisecond timestamp; PumpSpy uses 0 for never."""

    def read(coordinator: PumpSpyCoordinator) -> Value:
        value = coordinator.data.current.get(key)
        return dt_util.utc_from_timestamp(value / 1000) if value else None

    return read


def _number(key: str, divide: int = 1) -> Callable[[PumpSpyCoordinator], Value]:
    """Read a number."""

    def read(coordinator: PumpSpyCoordinator) -> Value:
        value: Any = coordinator.data.current.get(key)
        return None if value is None else value / divide

    return read


def _total(pump: str, period: str, field: str) -> Callable[[PumpSpyCoordinator], Value]:
    """Add up a pump's daily history for the current day, week or month."""

    def read(coordinator: PumpSpyCoordinator) -> Value:
        data = coordinator.data
        rows = data.main_days if pump == "main" else data.backup_days
        today = dt_util.now().date()
        return getattr(total_since(rows, period_start(period, today), today), field)

    return read


@dataclass(frozen=True, kw_only=True)
class PumpSpySensorDescription(SensorEntityDescription):
    """How to read a value, and whether a monitor has it."""

    value: Callable[[PumpSpyCoordinator], Value]
    exists: Callable[[PumpSpyData], bool]


def _has(key: str) -> Callable[[PumpSpyData], bool]:
    return lambda data: data.current.get(key) is not None


def _pump_sensors(pump: str) -> list[PumpSpySensorDescription]:
    """Describe the sensors that each pump has."""
    prefix = "" if pump == "main" else "backup_"
    has_pump = (lambda data: True) if pump == "main" else (lambda data: data.has_backup)
    sensors = [
        PumpSpySensorDescription(
            key=f"{pump}_last_cycle",
            translation_key=f"{pump}_last_cycle",
            device_class=SensorDeviceClass.TIMESTAMP,
            value=_time(f"{prefix}lastcycletime"),
            exists=_has(f"{prefix}lastcycletime"),
        ),
        PumpSpySensorDescription(
            key=f"{pump}_last_cycle_duration",
            translation_key=f"{pump}_last_cycle_duration",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            suggested_display_precision=1,
            value=_number(f"{prefix}cycleduration", 1000),
            exists=_has(f"{prefix}cycleduration"),
        ),
    ]
    for period in ("day", "week", "month"):
        sensors += [
            PumpSpySensorDescription(
                key=f"{pump}_cycles_{period}",
                translation_key=f"{pump}_cycles_{period}",
                state_class=SensorStateClass.TOTAL_INCREASING,
                value=_total(pump, period, "cycles"),
                exists=has_pump,
            ),
            PumpSpySensorDescription(
                key=f"{pump}_water_{period}",
                translation_key=f"{pump}_water_{period}",
                device_class=SensorDeviceClass.WATER,
                state_class=SensorStateClass.TOTAL_INCREASING,
                native_unit_of_measurement=UnitOfVolume.GALLONS,
                suggested_display_precision=0,
                value=_total(pump, period, "gallons"),
                exists=has_pump,
            ),
        ]
    return sensors


SENSORS = (
    *_pump_sensors("main"),
    *_pump_sensors("backup"),
    PumpSpySensorDescription(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value=_number("battery_charge_percentage"),
        exists=_has("battery_charge_percentage"),
    ),
    PumpSpySensorDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=_number("battery_voltage", 1000),
        exists=_has("battery_voltage"),
    ),
    PumpSpySensorDescription(
        key="signal_strength",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=_number("last_rssi"),
        exists=_has("last_rssi"),
    ),
    PumpSpySensorDescription(
        key="last_contact",
        translation_key="last_contact",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=_time("last_rssi_time"),
        exists=_has("last_rssi_time"),
    ),
    PumpSpySensorDescription(
        key="last_read",
        translation_key="last_read",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda coordinator: coordinator.last_read,
        exists=lambda data: True,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PumpSpyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors each monitor supports."""
    add_when_ready(
        entry,
        async_add_entities,
        lambda coordinator: [
            PumpSpySensor(coordinator, description)
            for description in SENSORS
            if description.exists(coordinator.data)
        ],
    )


class PumpSpySensor(PumpSpyEntity, SensorEntity):
    """A PumpSpy reading."""

    entity_description: PumpSpySensorDescription

    @property
    def native_value(self) -> Value:
        """Return the reading."""
        return self.entity_description.value(self.coordinator)
