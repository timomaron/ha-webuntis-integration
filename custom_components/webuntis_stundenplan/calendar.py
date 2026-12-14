"""
calendar.py – Stellt den Stundenplan als Kalender in Home Assistant bereit.

Jede Unterrichtsstunde wird ein Termin:
    Titel (summary):   "Physik"
    Ort   (location):  "327"     <- danach filtert die Automatisierung
    Beginn / Ende:     07:55 - 08:40
"""

from datetime import timedelta
import logging

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.util import dt as dt_util

from .webuntis import stunden_holen

# Damit wir Warnungen ins Protokoll von Home Assistant schreiben können
_LOGGER = logging.getLogger(__name__)

# Home Assistant ruft update() in diesem Abstand auf.
SCAN_INTERVAL = timedelta(minutes=15)


async def async_setup_entry(homeassistant, entry, async_add_entities):
    """Wird beim Start aufgerufen: Kalender bauen und anmelden.

    update_before_add=True: vorher einmal update() aufrufen,
    damit der Kalender gleich Termine hat.
    """
    async_add_entities([StundenplanKalender(entry)], update_before_add=True)


class StundenplanKalender(CalendarEntity):
    """Der Kalender. Er merkt sich die Termine in self.termine."""

    def __init__(self, entry):
        self.daten = entry.data  # Angaben aus dem Einrichtungsfenster
        self.termine = []        # wird in update() gefüllt
        self._attr_name = "WebUntis Stundenplan"  # -> calendar.webuntis_stundenplan
        self._attr_unique_id = entry.entry_id     # damit man ihn umbenennen kann

    def update(self):
        """Holt den Stundenplan von heute bis in 7 Tagen (alle 15 Minuten)."""
        heute = dt_util.now().date()
        try:
            stunden = stunden_holen(self.daten, heute, heute + timedelta(days=7))
        except Exception as fehler:
            # Kein Internet, WebUntis nicht erreichbar, ...
            # Dann behalten wir die alten Termine, die Heizung läuft weiter.
            _LOGGER.warning("WebUntis-Abruf fehlgeschlagen: %s", fehler)
            return

        # WebUntis liefert Uhrzeiten ohne Zeitzone. Wir nehmen die Zeitzone,
        # die in Home Assistant eingestellt ist (z. B. Europe/Berlin).
        zeitzone = dt_util.get_default_time_zone()

        # Jede Stunde in einen Termin von Home Assistant umwandeln
        neue_termine = []
        for stunde in stunden:
            neue_termine.append(
                CalendarEvent(
                    start=stunde["beginn"].replace(tzinfo=zeitzone),
                    end=stunde["ende"].replace(tzinfo=zeitzone),
                    summary=stunde["fach"],
                    location=stunde["raum"],
                )
            )
        self.termine = neue_termine

    @property
    def event(self):
        """Der Termin, der gerade läuft oder als Nächstes kommt.

        Daraus macht Home Assistant den Zustand: "on" während einer Stunde,
        sonst "off".
        """
        jetzt = dt_util.now()
        for termin in self.termine:
            if termin.end > jetzt:  # erster Termin, der noch nicht vorbei ist
                return termin
        return None

    async def async_get_events(self, homeassistant, start_date, end_date):
        """Alle Termine zwischen start_date und end_date.

        Wird von calendar.get_events in deiner Automatisierung benutzt.
        Auch Stunden, die gerade schon laufen, gehören dazu.
        """
        gefunden = []
        for termin in self.termine:
            if termin.end > start_date and termin.start < end_date:
                gefunden.append(termin)
        return gefunden
