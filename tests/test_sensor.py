"""Test in einem echten (Test-)Home-Assistant."""

from datetime import timedelta
from unittest.mock import patch

from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from .test_webuntis import STUNDEN

KONFIGURATION = {
    "sensor": [{
        "platform": "webuntis_stundenplan",
        "server": "nessa.webuntis.com",
        "schule": "meine-schule",
        "benutzer": "timo",
        "passwort": "geheim",
        "raeume": ["327"],
    }]
}
HOLEN = "custom_components.webuntis_stundenplan.webuntis.WebUntis.stunden_holen"


async def test_sensoren(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-07 07:00:00+01:00")

    with patch(HOLEN, return_value=STUNDEN) as holen:
        assert await async_setup_component(hass, "sensor", KONFIGURATION)
        await hass.async_block_till_done()

        # Um 7:00 Uhr: nächster Beginn 7:55, Ende 9:30 (Zeiten in UTC = -1 Std)
        assert hass.states.get("sensor.raum_327_nachster_beginn").state == "2026-12-07T06:55:00+00:00"
        assert hass.states.get("sensor.raum_327_ende").state == "2026-12-07T08:30:00+00:00"

        # Um 8:42 Uhr (Pause): nächster Beginn springt auf 11:45
        freezer.move_to("2026-12-07 08:42:00+01:00")
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get("sensor.raum_327_nachster_beginn").state == "2026-12-07T10:45:00+00:00"

        # Zwei Sensoren, aber nur EIN Abruf am Anfang + EINER nach >15 Minuten
        assert holen.call_count == 2


async def test_alter_stundenplan_bleibt_bei_fehler(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-07 07:00:00+01:00")
    with patch(HOLEN, return_value=STUNDEN):
        assert await async_setup_component(hass, "sensor", KONFIGURATION)
        await hass.async_block_till_done()

    with patch(HOLEN, side_effect=ConnectionError("kein Internet")):
        freezer.move_to("2026-12-07 07:30:00+01:00")
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()

    assert hass.states.get("sensor.raum_327_nachster_beginn").state == "2026-12-07T06:55:00+00:00"
