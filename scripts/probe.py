"""Zugang ohne Home Assistant testen.

Aufruf (Python 3.12+, Paket aiohttp nötig):
    pip install aiohttp
    python scripts/probe.py nessa.webuntis.com gym-beispiel benutzername

Das Passwort wird verdeckt abgefragt und nirgends gespeichert.
Ausgegeben werden die Stunden der nächsten 7 Tage und die gefundenen Räume.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
import getpass
from pathlib import Path
import importlib.util
import sys
from zoneinfo import ZoneInfo

import aiohttp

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


async def main(server: str, school: str, username: str) -> None:
    host, school_from_url = api.normalize_server(server)
    school = school or school_from_url or ""
    password = getpass.getpass(f"Passwort für {username}: ")
    async with aiohttp.ClientSession() as session:
        client = api.WebUntisClient(session, host, school, username, password)
        today = date.today()
        raw = await client.fetch(today, today + timedelta(days=7))
    lessons = tt.parse_lessons(raw.periods, ZoneInfo("Europe/Berlin"))
    print(f"\n{len(lessons)} Stunden gefunden:\n")
    for lesson in lessons:
        mark = " [Entfall]" if lesson.cancelled else (" [Änderung]" if lesson.irregular else "")
        print(f"  {lesson.start:%a %d.%m. %H:%M}-{lesson.end:%H:%M}  "
              f"{lesson.subject:<8} Raum {', '.join(lesson.rooms) or '-'}{mark}")
    print("\nRäume:", ", ".join(tt.known_rooms(lessons)) or "-")
    holidays = tt.parse_holidays(raw.holidays)
    upcoming = [h for h in holidays if h.end >= today][:3]
    print("Nächste Ferien:", "; ".join(f"{h.name} {h.start:%d.%m.}-{h.end:%d.%m.%Y}" for h in upcoming) or "-")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    args = sys.argv[1:]
    if len(args) == 2:  # Login-URL + Benutzer
        args = [args[0], "", args[1]]
    try:
        asyncio.run(main(*args))
    except api.WebUntisError as err:
        print(f"Fehler: {type(err).__name__}: {err}")
        sys.exit(2)
