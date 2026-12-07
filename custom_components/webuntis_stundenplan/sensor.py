"""Zeitstempel-Sensoren für Automatisierungen.

Die Raum-Sensoren sind für Zeit-Trigger mit Versatz gedacht, z. B.
"10 Minuten vor ``Raum 327 nächster Beginn`` auf 22 °C heizen".
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import WebUntisConfigEntry, WebUntisCoordinator
from .entity import WebUntisEntity, room_key
from .timetable import (
    Block,
    current_block,
    next_block,
    next_lesson,
    room_blocks,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WebUntisConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [NextLessonSensor(coordinator)]
    for room in coordinator.rooms:
        entities.append(RoomNextStartSensor(coordinator, room))
        entities.append(RoomEndSensor(coordinator, room))
    async_add_entities(entities)


def _block_attrs(block: Block | None) -> dict[str, Any]:
    if block is None:
        return {}
    return {
        "beginn": block.start.isoformat(),
        "ende": block.end.isoformat(),
        "faecher": block.subjects,
        "stunden": len(block.lessons),
    }


class NextLessonSensor(WebUntisEntity, SensorEntity):
    """Beginn der nächsten stattfindenden Stunde (egal in welchem Raum)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_translation_key = "next_lesson"

    def __init__(self, coordinator: WebUntisCoordinator) -> None:
        super().__init__(coordinator, "next_lesson")

    @property
    def native_value(self) -> datetime | None:
        lesson = next_lesson(self.coordinator.data.lessons, dt_util.now())
        return lesson.start if lesson else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        lesson = next_lesson(self.coordinator.data.lessons, dt_util.now())
        if lesson is None:
            return {}
        return {
            "fach": lesson.subject_long,
            "raum": ", ".join(lesson.rooms),
            "ende": lesson.end.isoformat(),
            "vertretung": lesson.irregular,
        }


class _RoomSensor(WebUntisEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: WebUntisCoordinator, room: str, key: str) -> None:
        super().__init__(coordinator, f"room_{room_key(room)}_{key}")
        self.room = room
        self._attr_translation_placeholders = {"room": room}

    def _blocks(self) -> list[Block]:
        return room_blocks(
            self.coordinator.data.lessons, self.room, self.coordinator.max_gap
        )


class RoomNextStartSensor(_RoomSensor):
    """Beginn des nächsten Unterrichtsblocks in einem Raum."""

    _attr_translation_key = "room_next_start"

    def __init__(self, coordinator: WebUntisCoordinator, room: str) -> None:
        super().__init__(coordinator, room, "next_start")

    @property
    def native_value(self) -> datetime | None:
        block = next_block(self._blocks(), dt_util.now())
        return block.start if block else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return _block_attrs(next_block(self._blocks(), dt_util.now()))


class RoomEndSensor(_RoomSensor):
    """Ende des laufenden Blocks, sonst Ende des nächsten Blocks."""

    _attr_translation_key = "room_end"

    def __init__(self, coordinator: WebUntisCoordinator, room: str) -> None:
        super().__init__(coordinator, room, "end")

    def _block(self) -> Block | None:
        blocks = self._blocks()
        now = dt_util.now()
        return current_block(blocks, now) or next_block(blocks, now)

    @property
    def native_value(self) -> datetime | None:
        block = self._block()
        return block.end if block else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return _block_attrs(self._block())
