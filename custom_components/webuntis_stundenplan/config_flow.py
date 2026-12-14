"""
config_flow.py – Das Einrichtungsfenster in der Home-Assistant-Oberfläche.

Wenn du unter "Einstellungen -> Geräte & Dienste -> Integration hinzufügen"
auf "WebUntis Stundenplan" tippst, läuft die Einrichtung in zwei Schritten:

  Schritt 1 ("user"):  Schule suchen, z. B. "Waltrop"
  Schritt 2 ("login"): Schule aus der Trefferliste auswählen,
                       Benutzername und Passwort eingeben

Den Server und den internen Login-Namen der Schule muss man NICHT kennen.
Beides liefert die WebUntis-Schulsuche (siehe schulen_suchen() in webuntis.py).

Nach Schritt 2 prüfen wir die Angaben mit einem echten Testabruf. Klappt
der, speichert Home Assistant die Angaben ("Config Entry") und startet die
Integration (siehe __init__.py). Sonst zeigen wir eine Fehlermeldung an.

Die Texte im Fenster (Überschriften, Feldnamen, Fehlermeldungen) stehen nicht
hier, sondern in translations/en.json.
"""

from datetime import date

import requests
import voluptuous as vol  # beschreibt, welche Felder das Fenster hat

from homeassistant.config_entries import ConfigFlow
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .webuntis import WebUntis, WebUntisFehler, schulen_suchen

# Der Name unserer Integration. Muss genau so heißen wie in manifest.json.
DOMAIN = "webuntis_stundenplan"


class WebUntisConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ablauf der Einrichtung.

    "domain=DOMAIN" sagt Home Assistant, zu welcher Integration dieses
    Fenster gehört.
    """

    VERSION = 1  # Version des gespeicherten Formats (für spätere Änderungen)

    def __init__(self):
        # Hier merken wir uns die Treffer aus Schritt 1 für Schritt 2.
        self.schulen = []

    # -----------------------------------------------------------------------
    # Schritt 1: Schule suchen
    # -----------------------------------------------------------------------
    async def async_step_user(self, eingabe=None):
        """Wird aufgerufen, wenn das Fenster geöffnet UND wenn es abgeschickt wird.

        - Beim Öffnen ist 'eingabe' None -> wir zeigen nur das leere Suchfeld.
        - Beim Abschicken enthält 'eingabe' z. B. {"search": "Waltrop"}.

        'async' bedeutet: Diese Funktion läuft in der Hauptschleife von Home
        Assistant und darf NICHT lange blockieren (sonst hängt die Oberfläche).
        """
        fehler = {}  # Fehlermeldungen für das Fenster, z. B. {"base": "no_school"}

        if eingabe is not None:
            try:
                # schulen_suchen() benutzt requests und WARTET auf das Internet.
                # In einer async-Funktion dürfen wir nicht warten. Deshalb
                # schicken wir den Aufruf in einen Hintergrund-Thread und warten
                # mit "await" auf das Ergebnis. So bleibt Home Assistant bedienbar.
                # self.hass ist von Home Assistant vorgegeben und darf nicht
                # umbenannt werden (anders als die Parameter in den anderen Dateien).
                self.schulen = await self.hass.async_add_executor_job(
                    schulen_suchen, eingabe["search"].strip()
                )
            except WebUntisFehler:
                # Meist: zu viele Treffer -> Suchtext genauer machen
                fehler["base"] = "too_many_schools"
            except requests.RequestException:
                fehler["base"] = "cannot_connect"
            else:
                if not self.schulen:
                    fehler["base"] = "no_school"
                else:
                    # Treffer gefunden -> weiter zu Schritt 2
                    return await self.async_step_login()

        # Fenster anzeigen: ein Textfeld "search". Nach einem Fehler steht der
        # alte Suchtext schon drin, damit man ihn nur verbessern muss.
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required("search"): str}), eingabe
            ),
            errors=fehler,
        )

    # -----------------------------------------------------------------------
    # Schritt 2: Schule auswählen und anmelden
    # -----------------------------------------------------------------------
    async def async_step_login(self, eingabe=None):
        """Zeigt die gefundenen Schulen zur Auswahl plus Benutzername/Passwort.

        Wird zweimal aufgerufen: einmal direkt aus Schritt 1 (eingabe ist
        None, wir zeigen das Fenster) und einmal beim Abschicken.
        """
        fehler = {}

        if eingabe is not None:
            # In der Auswahlliste steht als Wert die Nummer der Schule in
            # self.schulen ("0", "1", ...). Damit holen wir die ganze Schule.
            schule = self.schulen[int(eingabe["school"])]
            benutzer = eingabe["username"].strip()
            daten = {
                "server": schule["server"],
                "schule": schule["schule"],
                "benutzer": benutzer,
                "passwort": eingabe["password"],
            }

            # --- Doppelte Einrichtung verhindern ---
            # Jedes Konto bekommt eine eindeutige ID. Gibt es die schon,
            # bricht Home Assistant mit "bereits eingerichtet" ab.
            await self.async_set_unique_id(
                f"{daten['server']}_{daten['schule']}_{benutzer}".lower()
            )
            self._abort_if_unique_id_configured()

            # --- Testabruf bei WebUntis ---
            fehler = await self._testen(daten)

            # Kein Fehler? -> Angaben speichern, Einrichtung fertig.
            if not fehler:
                return self.async_create_entry(
                    title=f"{benutzer} ({schule['name']})",  # Name in der Liste
                    data=daten,                              # das wird gespeichert
                )

        # Auswahlliste bauen: Wert = Nummer, Text = Name und Adresse der Schule
        auswahl = [
            SelectOptionDict(value=str(nummer), label=f"{s['name']} – {s['adresse']}")
            for nummer, s in enumerate(self.schulen)
        ]
        felder = vol.Schema(
            {
                # Dropdown mit den Schulen, die erste ist vorausgewählt
                vol.Required("school", default="0"): SelectSelector(
                    SelectSelectorConfig(
                        options=auswahl, mode=SelectSelectorMode.DROPDOWN
                    )
                ),
                vol.Required("username"): str,
                # Passwortfeld: die Eingabe wird als ••• angezeigt
                vol.Required("password"): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="login",
            data_schema=self.add_suggested_values_to_schema(felder, eingabe),
            errors=fehler,
        )

    async def _testen(self, daten):
        """Meldet sich testweise bei WebUntis an und holt den heutigen Stundenplan.

        Gibt ein leeres Dictionary zurück, wenn alles stimmt, sonst z. B.
        {"base": "invalid_auth"}. Der Text dazu steht in translations/en.json.
        """
        webuntis = WebUntis(
            daten["server"], daten["schule"], daten["benutzer"], daten["passwort"]
        )
        heute = date.today()
        try:
            # Wie oben: Internet-Abruf im Hintergrund-Thread
            await self.hass.async_add_executor_job(
                webuntis.stunden_holen, heute, heute
            )
        except WebUntisFehler as fehler:
            # WebUntis hat geantwortet, aber mit einer Fehlermeldung
            if fehler.code == -8504:
                return {"base": "invalid_auth"}
            return {"base": "unknown"}
        except requests.RequestException:
            # Keine Antwort: kein Internet, Zeitüberschreitung
            return {"base": "cannot_connect"}
        except Exception:
            # Alles andere, z. B. ein Elternkonto ohne eigenen Stundenplan
            return {"base": "unknown"}
        return {}
