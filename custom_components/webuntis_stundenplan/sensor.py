"""
sensor.py – Die Sensoren, die in Home Assistant erscheinen.

Pro Raum gibt es zwei Sensoren:
  * "Raum 327 nächster Beginn"  -> wann beginnt der nächste Unterricht?
  * "Raum 327 Ende"             -> wann endet der aktuelle/nächste Unterricht?

Beide enthalten eine Uhrzeit. Damit kann eine Automatisierung z. B.
"10 Minuten vor Beginn auf 22 °C heizen" (siehe README).

Eingerichtet wird das Ganze in der configuration.yaml:

    sensor:
      - platform: webuntis_stundenplan
        server: nessa.webuntis.com
        schule: meine-schule
        benutzer: timo
        passwort: !secret webuntis_passwort
        raeume:
          - "327"
"""

from datetime import timedelta
import logging

import voluptuous as vol  # prüft, ob die Angaben in der YAML-Datei stimmen

from homeassistant.components.sensor import (
    PLATFORM_SCHEMA,
    SensorDeviceClass,
    SensorEntity,
)
import homeassistant.helpers.config_validation as cv
from homeassistant.util import dt as dt_util

from .webuntis import (  # unsere eigene Datei webuntis.py
    WebUntis,
    bloecke_fuer_raum,
    naechster_beginn,
    naechstes_ende,
)

# Damit wir Meldungen ins Home-Assistant-Protokoll schreiben können
_LOGGER = logging.getLogger(__name__)

# Wie oft Home Assistant die Sensoren aktualisiert: jede Minute.
# (Nötig, damit z. B. "nächster Beginn" pünktlich auf den nächsten Block springt.)
SCAN_INTERVAL = timedelta(minutes=1)

# Wie oft wir WIRKLICH bei WebUntis nachfragen: alle 15 Minuten.
# (Jede Minute zu fragen wäre unnötig und belastet den Server.)
ABRUF_INTERVALL = timedelta(minutes=15)

# Diese Angaben müssen bzw. dürfen in der configuration.yaml stehen.
# vol.Required = Pflicht, vol.Optional = freiwillig (mit Standardwert).
PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend(
    {
        vol.Required("server"): cv.string,
        vol.Required("schule"): cv.string,
        vol.Required("benutzer"): cv.string,
        vol.Required("passwort"): cv.string,
        vol.Required("raeume"): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional("max_pause", default=20): cv.positive_int,  # in Minuten
    }
)


def setup_platform(hass, config, add_entities, discovery_info=None):
    """Wird von Home Assistant beim Start EINMAL aufgerufen.

    'config' enthält die Angaben aus der configuration.yaml.
    Mit 'add_entities' melden wir unsere Sensoren bei Home Assistant an.
    """
    webuntis = WebUntis(
        config["server"], config["schule"], config["benutzer"], config["passwort"]
    )
    stundenplan = Stundenplan(webuntis)
    max_pause = timedelta(minutes=config["max_pause"])

    sensoren = []
    for raum in config["raeume"]:
        sensoren.append(BeginnSensor(stundenplan, raum, max_pause))
        sensoren.append(EndeSensor(stundenplan, raum, max_pause))

    # True = sofort einmal update() aufrufen, damit die Sensoren gleich Werte haben
    add_entities(sensoren, True)


class Stundenplan:
    """Gemeinsamer Speicher für den Stundenplan.

    Alle Sensoren benutzen DIESELBE Stundenplan-Instanz. So fragt nicht
    jeder Sensor einzeln bei WebUntis an, sondern es gibt nur einen Abruf
    alle 15 Minuten.
    """

    def __init__(self, webuntis):
        self.webuntis = webuntis
        self.stunden = []           # hier landet die Liste aus webuntis.py
        self.letzter_abruf = None   # wann wir zuletzt gefragt haben

    def aktualisieren(self):
        """Fragt bei WebUntis nach – aber höchstens alle 15 Minuten."""
        jetzt = dt_util.now()

        # Zuletzt vor weniger als 15 Minuten gefragt? Dann nichts tun.
        if self.letzter_abruf is not None and jetzt - self.letzter_abruf < ABRUF_INTERVALL:
            return

        self.letzter_abruf = jetzt
        heute = jetzt.date()
        try:
            # Stundenplan für heute bis in 7 Tagen holen
            self.stunden = self.webuntis.stunden_holen(heute, heute + timedelta(days=7))
        except Exception as fehler:
            # Kein Internet, WebUntis down, Passwort falsch, ...
            # Wir schreiben eine Warnung ins Protokoll und behalten einfach den
            # ALTEN Stundenplan. So läuft die Heizungssteuerung weiter.
            _LOGGER.warning("WebUntis-Abruf fehlgeschlagen: %s", fehler)


class BeginnSensor(SensorEntity):
    """Sensor: Wann beginnt der nächste Unterricht in diesem Raum?"""

    # TIMESTAMP sagt Home Assistant: "Mein Wert ist eine Uhrzeit."
    # Nur dann funktioniert er als Zeit-Trigger in Automatisierungen.
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, stundenplan, raum, max_pause):
        self.stundenplan = stundenplan
        self.raum = raum
        self.max_pause = max_pause
        self._attr_name = f"Raum {raum} nächster Beginn"
        # Eindeutige ID: Damit kannst du den Sensor in der Oberfläche umbenennen.
        self._attr_unique_id = f"webuntis_raum_{raum}_beginn"

    def update(self):
        """Wird von Home Assistant jede Minute aufgerufen (SCAN_INTERVAL)."""
        self.stundenplan.aktualisieren()
        bloecke = bloecke_fuer_raum(self.stundenplan.stunden, self.raum, self.max_pause)
        # Der Wert des Sensors = Beginn des nächsten Blocks
        self._attr_native_value = naechster_beginn(bloecke, dt_util.now())


class EndeSensor(SensorEntity):
    """Sensor: Wann endet der aktuelle (oder nächste) Unterricht in diesem Raum?"""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, stundenplan, raum, max_pause):
        self.stundenplan = stundenplan
        self.raum = raum
        self.max_pause = max_pause
        self._attr_name = f"Raum {raum} Ende"
        self._attr_unique_id = f"webuntis_raum_{raum}_ende"

    def update(self):
        self.stundenplan.aktualisieren()
        bloecke = bloecke_fuer_raum(self.stundenplan.stunden, self.raum, self.max_pause)
        self._attr_native_value = naechstes_ende(bloecke, dt_util.now())
