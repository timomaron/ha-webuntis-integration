"""Binärsensoren: Raum belegt, Schultag, Ferien."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import WebUntisConfigEntry, WebUntisCoordinator
from .entity import WebUntisEntity, room_key
from .timetable import active_lessons, current_block, holiday_on, room_blocks


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WebUntisConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = [
        SchoolDaySensor(coordinator),
        HolidaySensor(coordinator),
    ]
    entities.extend(RoomOccupiedSensor(coordinator, room) for room in coordinator.rooms)
    async_add_entities(entities)


class RoomOccupiedSensor(WebUntisEntity, BinarySensorEntity):
    """An, solange laut Stundenplan Unterricht im Raum ist (inkl. kurzer Pausen)."""

    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY
    _attr_translation_key = "room_occupied"

    def __init__(self, coordinator: WebUntisCoordinator, room: str) -> None:
        super().__init__(coordinator, f"room_{room_key(room)}_occupied")
        self.room = room
        self._attr_translation_placeholders = {"room": room}

    def _block(self):
        blocks = room_blocks(
            self.coordinator.data.lessons, self.room, self.coordinator.max_gap
        )
        return current_block(blocks, dt_util.now())

    @property
    def is_on(self) -> bool:
        return self._block() is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        block = self._block()
        if block is None:
            return {"raum": self.room}
        return {
            "raum": self.room,
            "beginn": block.start.isoformat(),
            "ende": block.end.isoformat(),
            "faecher": block.subjects,
        }


class SchoolDaySensor(WebUntisEntity, BinarySensorEntity):
    """An, wenn heute mindestens eine Stunde stattfindet."""

    _attr_translation_key = "school_day"

    def __init__(self, coordinator: WebUntisCoordinator) -> None:
        super().__init__(coordinator, "school_day")

    @property
    def is_on(self) -> bool:
        today = dt_util.now().date()
        return any(
            lesson.start.date() == today
            for lesson in active_lessons(self.coordinator.data.lessons)
        )


class HolidaySensor(WebUntisEntity, BinarySensorEntity):
    """An während der Ferien bzw. an schulfreien Tagen laut WebUntis."""

    _attr_translation_key = "holiday"

    def __init__(self, coordinator: WebUntisCoordinator) -> None:
        super().__init__(coordinator, "holiday")

    @property
    def is_on(self) -> bool:
        return holiday_on(self.coordinator.data.holidays, dt_util.now().date()) is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        holiday = holiday_on(self.coordinator.data.holidays, dt_util.now().date())
        if holiday is None:
            return {}
        return {
            "name": holiday.name,
            "beginn": holiday.start.isoformat(),
            "ende": holiday.end.isoformat(),
        }
