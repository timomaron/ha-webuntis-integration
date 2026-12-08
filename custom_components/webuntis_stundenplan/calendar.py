"""
calendar.py – Stellt den Stundenplan als Kalender in Home Assistant bereit.

Das ist ALLES, was die Integration in Home Assistant macht: ein Kalender.
Jede Unterrichtsstunde wird ein Termin:

    Titel (summary):   "Physik"
    Ort   (location):  "327"          <- danach filtert die Automatisierung
    Beginn / Ende:     07:55 - 08:40

Was mit dem Kalender passiert (z. B. Heizung steuern), entscheidest du
in einer Automatisierung (siehe README).

Eingerichtet wird der Kalender in der configuration.yaml:

    calendar:
      - platform: webuntis_stundenplan
        server: nessa.webuntis.com
        schule: meine-schule
        benutzer: timo
        passwort: !secret webuntis_passwort
"""

from datetime import date, timedelta
import logging

import voluptuous as vol  # prüft, ob die Angaben in der YAML-Datei stimmen

from homeassistant.components.calendar import (
    PLATFORM_SCHEMA,
    CalendarEntity,
    CalendarEvent,
)
import homeassistant.helpers.config_validation as cv
from homeassistant.util import dt as dt_util

from .webuntis import WebUntis  # unsere eigene Datei webuntis.py

# Damit wir Meldungen ins Home-Assistant-Protokoll schreiben können
_LOGGER = logging.getLogger(__name__)

# Wie oft Home Assistant update() aufruft, also bei WebUntis nachfragt.
# 15 Minuten reichen: Der Stundenplan ändert sich nicht minütlich.
SCAN_INTERVAL = timedelta(minutes=15)

# Wie viele Tage im Voraus wir den Stundenplan laden.
TAGE_IM_VORAUS = 7

# Diese Angaben müssen bzw. dürfen in der configuration.yaml stehen.
# vol.Required = Pflicht, vol.Optional = freiwillig (mit Standardwert).
PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend(
    {
        vol.Required("server"): cv.string,
        vol.Required("schule"): cv.string,
        vol.Required("benutzer"): cv.string,
        vol.Required("passwort"): cv.string,
        vol.Optional("name", default="WebUntis Stundenplan"): cv.string,
    }
)


def setup_platform(hass, config, add_entities, discovery_info=None):
    """Wird von Home Assistant beim Start EINMAL aufgerufen.

    'config' enthält die Angaben aus der configuration.yaml.
    Mit 'add_entities' melden wir unseren Kalender bei Home Assistant an.
    """
    webuntis = WebUntis(
        config["server"], config["schule"], config["benutzer"], config["passwort"]
    )
    kalender = StundenplanKalender(webuntis, config["name"], config["benutzer"])

    # True = sofort einmal update() aufrufen, damit der Kalender gleich Termine hat
    add_entities([kalender], True)


class StundenplanKalender(CalendarEntity):
    """Der Kalender. Er merkt sich die Termine und gibt sie Home Assistant."""

    def __init__(self, webuntis, name, benutzer):
        self.webuntis = webuntis
        self.termine = []  # Liste von CalendarEvent, wird in update() gefüllt
        self._attr_name = name  # -> Entität heißt z. B. calendar.webuntis_stundenplan
        # Eindeutige ID: Damit kannst du den Kalender in der Oberfläche umbenennen.
        self._attr_unique_id = f"webuntis_stundenplan_{benutzer}"

    def update(self):
        """Holt den Stundenplan von WebUntis.

        Home Assistant ruft diese Funktion alle 15 Minuten auf (SCAN_INTERVAL).
        Sie läuft in einem eigenen Hintergrund-Thread, deshalb darf sie
        "blockieren", also auf die Antwort aus dem Internet warten.
        """
        heute = date.today()
        try:
            stunden = self.webuntis.stunden_holen(
                heute, heute + timedelta(days=TAGE_IM_VORAUS)
            )
        except Exception as fehler:
            # Kein Internet, WebUntis down, Passwort falsch, ...
            # Wir schreiben eine Warnung ins Protokoll und behalten einfach die
            # ALTEN Termine. So läuft die Heizungssteuerung weiter.
            _LOGGER.warning("WebUntis-Abruf fehlgeschlagen: %s", fehler)
            return

        # Jede Stunde in einen Home-Assistant-Termin (CalendarEvent) umwandeln
        self.termine = [
            CalendarEvent(
                start=stunde["beginn"],
                end=stunde["ende"],
                summary=stunde["fach"],
                location=stunde["raum"],
            )
            for stunde in stunden
        ]

    @property
    def event(self):
        """Der aktuelle oder nächste Termin.

        Daraus macht Home Assistant den Zustand des Kalenders:
        "on" während einer Stunde, sonst "off". Bei Beginn und Ende eines
        Termins aktualisiert Home Assistant den Zustand von selbst.
        """
        jetzt = dt_util.now()
        for termin in self.termine:  # Termine sind nach Beginn sortiert
            if termin.end > jetzt:   # erster Termin, der noch nicht vorbei ist
                return termin
        return None

    async def async_get_events(self, hass, start_date, end_date):
        """Alle Termine in einem Zeitraum.

        Wird z. B. von der Aktion calendar.get_events in deiner Automatisierung
        und von der Kalenderansicht in Home Assistant benutzt.

        Ein Termin gehört dazu, wenn er sich mit dem Zeitraum überschneidet:
        er endet NACH dem Anfang und beginnt VOR dem Ende des Zeitraums.
        So sind auch Stunden dabei, die gerade schon laufen.
        """
        return [
            termin
            for termin in self.termine
            if termin.end > start_date and termin.start < end_date
        ]
