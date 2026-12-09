"""Tests für das Einrichtungsfenster (config_flow.py)."""

from unittest.mock import patch

import requests

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.webuntis_stundenplan.webuntis import WebUntisFehler

HOLEN = "custom_components.webuntis_stundenplan.webuntis.WebUntis.stunden_holen"
SUCHEN = "custom_components.webuntis_stundenplan.config_flow.schulen_suchen"

SCHULEN = [
    {"name": "Testgymnasium", "adresse": "12345 Musterstadt",
     "server": "nessa.webuntis.com", "schule": "test-gym"},
    {"name": "Testrealschule", "adresse": "12345 Musterstadt",
     "server": "ajax.webuntis.com", "schule": "test-rs"},
]
ANMELDUNG = {"schule": "1", "benutzer": "timo", "passwort": "geheim"}


async def fenster_oeffnen(hass):
    ergebnis = await hass.config_entries.flow.async_init(
        "webuntis_stundenplan", context={"source": config_entries.SOURCE_USER})
    assert ergebnis["type"] is FlowResultType.FORM
    assert ergebnis["step_id"] == "user"
    return ergebnis["flow_id"]


async def suchen(hass, fenster, **patch_args):
    with patch(SUCHEN, **patch_args):
        return await hass.config_entries.flow.async_configure(
            fenster, {"suche": "Musterstadt"})


async def test_einrichtung_klappt(hass):
    fenster = await fenster_oeffnen(hass)

    # Schritt 1: Suche liefert zwei Schulen -> Schritt 2 mit Auswahlliste
    ergebnis = await suchen(hass, fenster, return_value=SCHULEN)
    assert ergebnis["step_id"] == "anmelden"

    # Schritt 2: zweite Schule wählen und anmelden
    with patch(HOLEN, return_value=[]):
        ergebnis = await hass.config_entries.flow.async_configure(fenster, ANMELDUNG)
        await hass.async_block_till_done()

    assert ergebnis["type"] is FlowResultType.CREATE_ENTRY
    assert ergebnis["title"] == "timo (Testrealschule)"
    # Server und Login-Name kommen aus der Schulsuche, nicht vom Benutzer
    assert ergebnis["data"] == {
        "server": "ajax.webuntis.com", "schule": "test-rs",
        "benutzer": "timo", "passwort": "geheim",
    }
    assert hass.states.get("calendar.webuntis_stundenplan") is not None


async def test_fehler_bei_der_suche(hass):
    faelle = [
        ({"return_value": []}, "keine_schule"),
        ({"side_effect": WebUntisFehler("too many results", -6003)}, "zu_viele_schulen"),
        ({"side_effect": requests.ConnectionError()}, "keine_verbindung"),
    ]
    for patch_args, erwartet in faelle:
        fenster = await fenster_oeffnen(hass)
        ergebnis = await suchen(hass, fenster, **patch_args)
        assert ergebnis["step_id"] == "user"
        assert ergebnis["errors"] == {"base": erwartet}
        hass.config_entries.flow.async_abort(fenster)


async def test_fehler_bei_der_anmeldung(hass):
    faelle = [
        (WebUntisFehler("bad credentials", -8504), "falsches_passwort"),
        (requests.ConnectionError(), "keine_verbindung"),
        (KeyError("personId"), "unbekannt"),
    ]
    for ausnahme, erwartet in faelle:
        fenster = await fenster_oeffnen(hass)
        await suchen(hass, fenster, return_value=SCHULEN)
        with patch(HOLEN, side_effect=ausnahme):
            ergebnis = await hass.config_entries.flow.async_configure(fenster, ANMELDUNG)
        assert ergebnis["step_id"] == "anmelden"
        assert ergebnis["errors"] == {"base": erwartet}
        hass.config_entries.flow.async_abort(fenster)


async def test_nicht_doppelt(hass):
    for _ in range(2):
        fenster = await fenster_oeffnen(hass)
        await suchen(hass, fenster, return_value=SCHULEN)
        with patch(HOLEN, return_value=[]):
            ergebnis = await hass.config_entries.flow.async_configure(fenster, ANMELDUNG)
            await hass.async_block_till_done()
    assert ergebnis["type"] is FlowResultType.ABORT
    assert ergebnis["reason"] == "already_configured"
