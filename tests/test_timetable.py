"""Tests der Stundenplan-Logik (ohne Home Assistant)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
import importlib.util
import sys
from zoneinfo import ZoneInfo

PKG = Path(__file__).parents[1] / "custom_components" / "webuntis_stundenplan"


def _load(name: str):
    """Modul direkt aus der Datei laden, ohne den Ordner in sys.path zu legen
    (sonst würde calendar.py das gleichnamige Standardmodul verdecken)."""
    path = PKG / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"webuntis_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


api = _load("api")
tt = _load("timetable")

TZ = ZoneInfo("Europe/Berlin")


def period(pid, start, end, room="327", subject="PH", code=None, day=20261207):
    p = {
        "id": pid,
        "date": day,
        "startTime": start,
        "endTime": end,
        "su": [{"id": 1, "name": subject, "longname": "Physik"}],
        "ro": [{"id": 2, "name": room, "longname": f"Raum {room}"}],
    }
    if code:
        p["code"] = code
    return p


def at(hh, mm, day=7):
    return datetime(2026, 12, day, hh, mm, tzinfo=TZ)


PERIODS = [
    period(1, 755, 840),
    period(2, 845, 930),  # 5 min Pause -> selber Block
    period(3, 950, 1035, room="112"),
    period(4, 1145, 1230),  # 75 min nach Block 1 -> neuer Block
    period(5, 1235, 1320, code="cancelled"),
    period(1, 755, 840),  # Duplikat
]


def test_parse_lessons_sorted_and_deduplicated():
    lessons = tt.parse_lessons(PERIODS, TZ)
    assert len(lessons) == 5
    assert lessons[0].start == at(7, 55)
    assert lessons[0].subject == "PH"
    assert lessons[0].subject_long == "Physik"
    assert lessons[0].rooms == ("327",)
    assert lessons[-1].cancelled


def test_room_blocks_merge_short_breaks_and_skip_cancelled():
    lessons = tt.parse_lessons(PERIODS, TZ)
    blocks = tt.room_blocks(lessons, "327", timedelta(minutes=20))
    assert [(b.start, b.end) for b in blocks] == [
        (at(7, 55), at(9, 30)),
        (at(11, 45), at(12, 30)),  # entfallene 12:35-Stunde fehlt
    ]
    assert blocks[0].subjects == ["PH", "PH"]


def test_room_blocks_no_merge_with_zero_gap():
    lessons = tt.parse_lessons(PERIODS, TZ)
    blocks = tt.room_blocks(lessons, "327", timedelta(0))
    assert len(blocks) == 3


def test_room_match_is_case_insensitive():
    lessons = tt.parse_lessons([period(1, 800, 845, room="A101")], TZ)
    assert len(tt.room_blocks(lessons, " a101 ", timedelta(0))) == 1


def test_current_and_next_block():
    blocks = tt.room_blocks(tt.parse_lessons(PERIODS, TZ), "327", timedelta(minutes=20))
    assert tt.current_block(blocks, at(8, 42)) is blocks[0]  # in der Pause
    assert tt.current_block(blocks, at(9, 30)) is None  # Ende exklusiv
    assert tt.next_block(blocks, at(7, 0)) is blocks[0]
    assert tt.next_block(blocks, at(8, 0)) is blocks[1]  # läuft schon -> nächster
    assert tt.next_block(blocks, at(13, 0)) is None


def test_next_and_current_lesson_ignore_cancelled():
    lessons = tt.parse_lessons(PERIODS, TZ)
    assert tt.next_lesson(lessons, at(12, 0)) is None
    assert tt.current_lesson(lessons, at(10, 0)).rooms == ("112",)


def test_holidays():
    holidays = tt.parse_holidays(
        [
            {"id": 1, "name": "Weih", "longName": "Weihnachtsferien",
             "startDate": 20261221, "endDate": 20270105},
            {"broken": True},
        ]
    )
    assert len(holidays) == 1
    assert tt.holiday_on(holidays, date(2026, 12, 24)).name == "Weihnachtsferien"
    assert tt.holiday_on(holidays, date(2027, 1, 5)) is not None
    assert tt.holiday_on(holidays, date(2027, 1, 6)) is None


def test_known_rooms():
    lessons = tt.parse_lessons(PERIODS, TZ)
    assert tt.known_rooms(lessons) == ["112", "327"]


def test_missing_fields_are_skipped():
    lessons = tt.parse_lessons([{"id": 9}, {"date": 20261207, "startTime": 800,
                                            "endTime": 845}], TZ)
    assert len(lessons) == 1
    assert lessons[0].rooms == ()
    assert lessons[0].subject == "Unterricht"


def test_normalize_server():
    assert api.normalize_server("nessa.webuntis.com") == ("nessa.webuntis.com", None)
    assert api.normalize_server(
        "https://Nessa.WebUntis.com/WebUntis/?school=gym-test#/basic/login"
    ) == ("nessa.webuntis.com", "gym-test")


def test_to_untis_date():
    assert api.to_untis_date(date(2026, 1, 5)) == 20260105
