"""Shared entity code for PumpSpy."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import PumpSpyConfigEntry, PumpSpyCoordinator


class PumpSpyEntity(CoordinatorEntity[PumpSpyCoordinator]):
    """An entity that belongs to one monitor."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: PumpSpyCoordinator, description: EntityDescription
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        device = coordinator.device
        current = coordinator.data.current
        self._attr_unique_id = f"{device.id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device.id)},
            manufacturer=MANUFACTURER,
            name=current.get("user_nickname") or device.type_name,
            model=device.type_name,
            hw_version=current.get("hardware_rev"),
            sw_version=current.get("firmware_rev"),
        )


@callback
def add_when_ready(
    entry: PumpSpyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    build: Callable[[PumpSpyCoordinator], Iterable[Entity]],
) -> None:
    """Add each monitor's entities as soon as it has readings."""

    def add(coordinator: PumpSpyCoordinator) -> None:
        added = False

        @callback
        def check() -> None:
            nonlocal added
            if not added and coordinator.data is not None:
                added = True
                async_add_entities(build(coordinator))

        check()
        if not added:
            entry.async_on_unload(coordinator.async_add_listener(check))

    for coordinator in entry.runtime_data:
        add(coordinator)
