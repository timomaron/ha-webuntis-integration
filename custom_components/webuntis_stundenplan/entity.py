"""Gemeinsame Basisklasse der Entitäten."""

from __future__ import annotations

from homeassistant.const import CONF_USERNAME
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import CONF_SCHOOL, DOMAIN
from .coordinator import WebUntisCoordinator


class WebUntisEntity(CoordinatorEntity[WebUntisCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: WebUntisCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"WebUntis {entry.data[CONF_USERNAME]}",
            manufacturer="Untis GmbH",
            model=f"Stundenplan ({entry.data[CONF_SCHOOL]})",
            entry_type=DeviceEntryType.SERVICE,
        )


def room_key(room: str) -> str:
    return slugify(room) or "raum"
