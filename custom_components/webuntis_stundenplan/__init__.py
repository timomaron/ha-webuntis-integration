"""
WebUntis Stundenplan – eine einfache Home-Assistant-Integration.

Aufbau:
  * config_flow.py -> Einrichtungsfenster (Schule suchen, Benutzer, Passwort)
  * __init__.py    -> diese Datei: startet und stoppt die Integration
  * calendar.py    -> Stundenplan als Kalender an Home Assistant geben
  * webuntis.py    -> Stundenplan von WebUntis holen

Ablauf: Nach der Einrichtung im Fenster speichert Home Assistant die
Angaben als "Config Entry" (Eintrag unter Geräte & Dienste). Bei jedem
Start von Home Assistant wird dann async_setup_entry() aufgerufen.
"""

from homeassistant.const import Platform

# Welche Arten von Entitäten unsere Integration hat: nur einen Kalender.
# Home Assistant lädt dafür die Datei calendar.py.
PLATFORMS = [Platform.CALENDAR]


async def async_setup_entry(homeassistant, entry):
    """Startet die Integration für einen Eintrag (= ein WebUntis-Konto).

    'entry.data' enthält die Angaben aus dem Einrichtungsfenster.
    Wir geben den Eintrag einfach an calendar.py weiter.
    """
    await homeassistant.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True  # True = Start hat geklappt


async def async_unload_entry(homeassistant, entry):
    """Stoppt die Integration, z. B. wenn du den Eintrag löschst."""
    return await homeassistant.config_entries.async_unload_platforms(entry, PLATFORMS)
