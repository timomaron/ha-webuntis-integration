"""Kalender mit dem eigenen Stundenplan."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import WebUntisConfigEntry, WebUntisCoordinator
from .entity import WebUntisEntity
from .timetable import Lesson


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WebUntisConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([WebUntisCalendar(entry.runtime_data)])


def _to_event(lesson: Lesson) -> CalendarEvent:
    summary = lesson.subject_long
    if lesson.cancelled:
        summary = f"Entfall: {summary}"
    description = lesson.info
    if lesson.irregular:
        description = f"Vertretung/Änderung. {description}".strip()
    return CalendarEvent(
        start=lesson.start,
        end=lesson.end,
        summary=summary,
        location=", ".join(lesson.rooms) or None,
        description=description or None,
        uid=lesson.uid,
    )


class WebUntisCalendar(WebUntisEntity, CalendarEntity):
    _attr_translation_key = "timetable"

    def __init__(self, coordinator: WebUntisCoordinator) -> None:
        super().__init__(coordinator, "calendar")

    def _lessons(self) -> list[Lesson]:
        lessons = self.coordinator.data.lessons
        if self.coordinator.show_cancelled:
            return lessons
        return [lesson for lesson in lessons if not lesson.cancelled]

    @property
    def event(self) -> CalendarEvent | None:
        """Aktuelle oder nächste Stunde."""
        now = dt_util.now()
        for lesson in self._lessons():
            if lesson.end > now:
                return _to_event(lesson)
        return None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [
            _to_event(lesson)
            for lesson in self._lessons()
            if lesson.end > start_date and lesson.start < end_date
        ]
