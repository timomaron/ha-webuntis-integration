"""
config_flow.py – Das Einrichtungsfenster in der Home-Assistant-Oberfläche.

Wenn du unter "Einstellungen -> Geräte & Dienste -> Integration hinzufügen"
auf "WebUntis Stundenplan" tippst, erscheint ein Fenster mit vier Feldern:

    Server, Schule, Benutzername, Passwort

Nach dem Absenden prüfen wir die Angaben mit einem echten Testabruf bei
WebUntis. Klappt der, speichert Home Assistant die Angaben ("Config Entry")
und startet die Integration (siehe __init__.py). Klappt er nicht, zeigen wir
eine Fehlermeldung im Fenster an.

Die Texte im Fenster (Überschrift, Feldnamen, Fehlermeldungen) stehen nicht
hier, sondern in translations/de.json und translations/en.json.
"""

from datetime import date

import requests
import voluptuous as vol  # beschreibt, welche Felder das Fenster hat

from homeassistant.config_entries import ConfigFlow
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .webuntis import WebUntis, WebUntisFehler

# Der Name unserer Integration. Muss genau so heißen wie in manifest.json.
DOMAIN = "webuntis_stundenplan"

# Die Felder im Einrichtungsfenster.
# vol.Required = Pflichtfeld. "str" = normales Textfeld.
# Beim Passwort nehmen wir ein Passwortfeld, das die Eingabe als ••• zeigt.
FELDER = vol.Schema(
    {
        vol.Required("server"): str,
        vol.Required("schule"): str,
        vol.Required("benutzer"): str,
        vol.Required("passwort"): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


class WebUntisConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ablauf der Einrichtung.

    "domain=DOMAIN" sagt Home Assistant, zu welcher Integration dieses
    Fenster gehört.
    """

    VERSION = 1  # Version des gespeicherten Formats (für spätere Änderungen)

    async def async_step_user(self, eingabe=None):
        """Wird aufgerufen, wenn das Fenster geöffnet UND wenn es abgeschickt wird.

        - Beim Öffnen ist 'eingabe' None -> wir zeigen nur das leere Fenster.
        - Beim Abschicken enthält 'eingabe' die Felder, z. B.
          {"server": "...", "schule": "...", "benutzer": "...", "passwort": "..."}

        'async' bedeutet: Diese Funktion läuft in der Hauptschleife von Home
        Assistant und darf NICHT lange blockieren (sonst hängt die Oberfläche).
        """
        fehler = {}  # Fehlermeldungen für das Fenster, z. B. {"base": "falsches_passwort"}

        if eingabe is not None:
            # --- Eingaben aufräumen ---
            # Falls jemand "https://thh-gym-waltrop.webuntis.com/today" einfügt,
            # behalten wir nur "thh-gym-waltrop.webuntis.com".
            server = eingabe["server"].strip().replace("https://", "").split("/")[0]
            schule = eingabe["schule"].strip()
            benutzer = eingabe["benutzer"].strip()
            daten = {
                "server": server,
                "schule": schule,
                "benutzer": benutzer,
                "passwort": eingabe["passwort"],
            }

            # --- Doppelte Einrichtung verhindern ---
            # Jedes Konto bekommt eine eindeutige ID. Gibt es die schon,
            # bricht Home Assistant mit "bereits eingerichtet" ab.
            await self.async_set_unique_id(f"{server}_{schule}_{benutzer}".lower())
            self._abort_if_unique_id_configured()

            # --- Testabruf bei WebUntis ---
            fehler = await self._testen(daten)

            # Kein Fehler? -> Angaben speichern, Einrichtung fertig.
            if not fehler:
                return self.async_create_entry(
                    title=f"{benutzer} ({schule})",  # so heißt der Eintrag in der Liste
                    data=daten,                      # das wird gespeichert
                )

        # Fenster anzeigen: beim ersten Öffnen leer, nach einem Fehler mit
        # Fehlermeldung und den bisherigen Eingaben (damit man nicht alles
        # neu tippen muss).
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(FELDER, eingabe),
            errors=fehler,
        )

    async def _testen(self, daten):
        """Meldet sich testweise bei WebUntis an und holt den heutigen Stundenplan.

        Gibt ein leeres Dictionary zurück, wenn alles stimmt, sonst z. B.
        {"base": "falsches_passwort"}. Der Text dazu steht in translations/de.json.
        """
        webuntis = WebUntis(
            daten["server"], daten["schule"], daten["benutzer"], daten["passwort"]
        )
        heute = date.today()
        try:
            # stunden_holen() benutzt requests und WARTET auf das Internet.
            # In einer async-Funktion dürfen wir nicht warten. Deshalb schicken
            # wir den Aufruf in einen Hintergrund-Thread und warten mit "await"
            # auf das Ergebnis. So bleibt Home Assistant währenddessen bedienbar.
            await self.hass.async_add_executor_job(
                webuntis.stunden_holen, heute, heute
            )
        except WebUntisFehler as fehler:
            # WebUntis hat geantwortet, aber mit einer Fehlermeldung
            if fehler.code == -8500:
                return {"base": "falsche_schule"}
            if fehler.code == -8504:
                return {"base": "falsches_passwort"}
            return {"base": "unbekannt"}
        except requests.RequestException:
            # Keine Antwort: falscher Server, kein Internet, Zeitüberschreitung
            return {"base": "keine_verbindung"}
        except Exception:
            # Alles andere, z. B. ein Elternkonto ohne eigenen Stundenplan
            return {"base": "unbekannt"}
        return {}
