"""Tests für das Einrichtungsfenster (config_flow.py)."""

from unittest.mock import patch

import requests

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.webuntis_stundenplan.webuntis import WebUntisFehler

HOLEN = "custom_components.webuntis_stundenplan.webuntis.WebUntis.stunden_holen"
EINGABE = {
    "server": "https://thh-gym-waltrop.webuntis.com/today",  # ganze URL eingefügt
    "schule": "meine-schule",
    "benutzer": "timo",
    "passwort": "geheim",
}


async def fenster_oeffnen(hass):
    ergebnis = await hass.config_entries.flow.async_init(
        "webuntis_stundenplan", context={"source": config_entries.SOURCE_USER})
    assert ergebnis["type"] is FlowResultType.FORM
    return ergebnis["flow_id"]


async def test_einrichtung_klappt(hass):
    fenster = await fenster_oeffnen(hass)
    with patch(HOLEN, return_value=[]):
        ergebnis = await hass.config_entries.flow.async_configure(fenster, EINGABE)
        await hass.async_block_till_done()

    assert ergebnis["type"] is FlowResultType.CREATE_ENTRY
    assert ergebnis["title"] == "timo (meine-schule)"
    # Server wurde aus der URL herausgeschnitten
    assert ergebnis["data"]["server"] == "thh-gym-waltrop.webuntis.com"
    assert hass.states.get("calendar.webuntis_stundenplan") is not None


async def test_fehlermeldungen(hass):
    faelle = [
        (WebUntisFehler("invalid schoolname", -8500), "falsche_schule"),
        (WebUntisFehler("bad credentials", -8504), "falsches_passwort"),
        (requests.ConnectionError("kein Server"), "keine_verbindung"),
        (KeyError("personId"), "unbekannt"),
    ]
    for ausnahme, erwartet in faelle:
        fenster = await fenster_oeffnen(hass)
        with patch(HOLEN, side_effect=ausnahme):
            ergebnis = await hass.config_entries.flow.async_configure(fenster, EINGABE)
        assert ergebnis["type"] is FlowResultType.FORM
        assert ergebnis["errors"] == {"base": erwartet}
        hass.config_entries.flow.async_abort(fenster)  # Fenster schließen


async def test_nicht_doppelt(hass):
    for _ in range(2):
        fenster = await fenster_oeffnen(hass)
        with patch(HOLEN, return_value=[]):
            ergebnis = await hass.config_entries.flow.async_configure(fenster, EINGABE)
            await hass.async_block_till_done()
    assert ergebnis["type"] is FlowResultType.ABORT
    assert ergebnis["reason"] == "already_configured"
