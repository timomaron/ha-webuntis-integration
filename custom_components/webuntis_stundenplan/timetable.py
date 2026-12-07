"""Aufbereitung der WebUntis-Daten.

Reine Python-Logik ohne Home-Assistant-Abhängigkeit, damit sie sich mit
pytest direkt testen lässt.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from typing import Any


@dataclass(frozen=True)
class Lesson:
    """Eine Unterrichtsstunde aus dem Stundenplan."""

    uid: str
    start: datetime
    end: datetime
    subject: str
    subject_long: str
    rooms: tuple[str, ...]
    cancelled: bool
    irregular: bool
    info: str

    def in_room(self, room: str) -> bool:
        key = normalize_room(room)
        return any(normalize_room(r) == key for r in self.rooms)


@dataclass(frozen=True)
class Block:
    """Zusammenhängender Unterricht in einem Raum (Stunden mit kurzen Pausen)."""

    room: str
    start: datetime
    end: datetime
    lessons: tuple[Lesson, ...]

    @property
    def subjects(self) -> list[str]:
        return [lesson.subject for lesson in self.lessons]


@dataclass(frozen=True)
class Holiday:
    """Ferien oder schulfreier Tag."""

    name: str
    start: date
    end: date  # einschließlich

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


def normalize_room(room: str) -> str:
    return room.strip().casefold()


def parse_untis_date(value: int) -> date:
    return date(value // 10000, value // 100 % 100, value % 100)


def parse_untis_datetime(day: int, time: int, tz: tzinfo) -> datetime:
    """20261207 + 755 -> 2026-12-07 07:55 in der Zeitzone der Schule."""
    d = parse_untis_date(day)
    return datetime(d.year, d.month, d.day, time // 100, time % 100, tzinfo=tz)


def _names(items: Any, key: str = "name") -> tuple[str, ...]:
    if not isinstance(items, list):
        return ()
    return tuple(str(i[key]) for i in items if isinstance(i, dict) and i.get(key))


def parse_lessons(periods: Iterable[dict[str, Any]], tz: tzinfo) -> list[Lesson]:
    """WebUntis-Perioden in sortierte, eindeutige Stunden umwandeln."""
    lessons: dict[str, Lesson] = {}
    for p in periods:
        try:
            start = parse_untis_datetime(p["date"], p["startTime"], tz)
            end = parse_untis_datetime(p["date"], p["endTime"], tz)
        except (KeyError, TypeError, ValueError):
            continue
        subjects = p.get("su") or []
        subject = ", ".join(_names(subjects)) or (p.get("lstext") or "Unterricht")
        subject_long = ", ".join(_names(subjects, "longname")) or subject
        info = " ".join(
            str(p[k]).strip() for k in ("substText", "info", "lstext") if p.get(k)
        )
        uid = f"{p.get('id', '')}-{p['date']}-{p['startTime']}"
        lessons[uid] = Lesson(
            uid=uid,
            start=start,
            end=end,
            subject=subject,
            subject_long=subject_long,
            rooms=_names(p.get("ro")),
            cancelled=p.get("code") == "cancelled",
            irregular=p.get("code") == "irregular",
            info=info,
        )
    return sorted(lessons.values(), key=lambda lesson: (lesson.start, lesson.end))


def parse_holidays(raw: Iterable[dict[str, Any]]) -> list[Holiday]:
    holidays = []
    for h in raw:
        try:
            holidays.append(
                Holiday(
                    name=str(h.get("longName") or h.get("name") or "Ferien"),
                    start=parse_untis_date(h["startDate"]),
                    end=parse_untis_date(h["endDate"]),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(holidays, key=lambda h: h.start)


def active_lessons(lessons: Iterable[Lesson]) -> list[Lesson]:
    """Nur Stunden, die tatsächlich stattfinden."""
    return [lesson for lesson in lessons if not lesson.cancelled]


def room_blocks(
    lessons: Iterable[Lesson], room: str, max_gap: timedelta
) -> list[Block]:
    """Stunden eines Raums zu Blöcken zusammenfassen.

    Liegen zwischen zwei Stunden im selben Raum höchstens ``max_gap``,
    gelten sie als ein Block. So wird in kurzen Pausen nicht abgesenkt.
    """
    blocks: list[Block] = []
    current: list[Lesson] = []
    end: datetime | None = None
    for lesson in active_lessons(lessons):
        if not lesson.in_room(room):
            continue
        if current and end is not None and lesson.start - end <= max_gap:
            current.append(lesson)
            end = max(end, lesson.end)
            continue
        if current and end is not None:
            blocks.append(Block(room, current[0].start, end, tuple(current)))
        current = [lesson]
        end = lesson.end
    if current and end is not None:
        blocks.append(Block(room, current[0].start, end, tuple(current)))
    return blocks


def current_block(blocks: Iterable[Block], now: datetime) -> Block | None:
    for block in blocks:
        if block.start <= now < block.end:
            return block
    return None


def next_block(blocks: Iterable[Block], now: datetime) -> Block | None:
    """Nächster Block, der nach ``now`` beginnt."""
    for block in blocks:
        if block.start > now:
            return block
    return None


def next_lesson(lessons: Iterable[Lesson], now: datetime) -> Lesson | None:
    for lesson in active_lessons(lessons):
        if lesson.start > now:
            return lesson
    return None


def current_lesson(lessons: Iterable[Lesson], now: datetime) -> Lesson | None:
    for lesson in active_lessons(lessons):
        if lesson.start <= now < lesson.end:
            return lesson
    return None


def holiday_on(holidays: Iterable[Holiday], day: date) -> Holiday | None:
    for holiday in holidays:
        if holiday.contains(day):
            return holiday
    return None


def known_rooms(lessons: Iterable[Lesson]) -> list[str]:
    """Alle Räume, die im Stundenplan vorkommen (für die Auswahl im Menü)."""
    rooms: dict[str, str] = {}
    for lesson in lessons:
        for room in lesson.rooms:
            rooms.setdefault(normalize_room(room), room)
    return sorted(rooms.values(), key=normalize_room)
