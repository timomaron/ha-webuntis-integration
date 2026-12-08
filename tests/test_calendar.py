"""Test in einem echten (Test-)Home-Assistant, mit der Automatisierung aus dem README."""

from unittest.mock import patch

from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from .test_webuntis import uhr

STUNDEN = [
    {"beginn": uhr(7, 55), "ende": uhr(8, 40), "fach": "Physik", "raum": "327"},
    {"beginn": uhr(8, 45), "ende": uhr(9, 30), "fach": "Physik", "raum": "327"},
    {"beginn": uhr(9, 50), "ende": uhr(10, 35), "fach": "Mathe", "raum": "3270"},
]
DATEN = {
    "server": "nessa.webuntis.com",
    "schule": "meine-schule",
    "benutzer": "timo",
    "passwort": "geheim",
}


async def einrichten(hass):
    """Wie nach dem Einrichtungsfenster: gespeicherten Eintrag anlegen und starten."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    eintrag = MockConfigEntry(domain="webuntis_stundenplan", data=DATEN)
    eintrag.add_to_hass(hass)
    assert await hass.config_entries.async_setup(eintrag.entry_id)
    await hass.async_block_till_done()
    return eintrag
HOLEN = "custom_components.webuntis_stundenplan.webuntis.WebUntis.stunden_holen"
KALENDER = "calendar.webuntis_stundenplan"


async def termine(hass, dauer_minuten):
    antwort = await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": KALENDER, "duration": {"minutes": dauer_minuten}},
        blocking=True, return_response=True)
    return antwort[KALENDER]["events"]


async def test_kalender(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-07 07:30:00+01:00")

    with patch(HOLEN, return_value=STUNDEN):
        await einrichten(hass)

    zustand = hass.states.get(KALENDER)
    assert zustand.state == "off"                    # 7:30 noch kein Unterricht
    assert zustand.attributes["location"] == "327"   # nächster Termin
    assert zustand.attributes["message"] == "Physik"

    # 7:30 + 15 min: Die 7:55-Stunde ist noch NICHT im Fenster
    assert await termine(hass, 15) == []
    # 7:45: jetzt schon (Vorheizen)
    freezer.move_to("2026-12-07 07:45:00+01:00")
    assert [t["location"] for t in await termine(hass, 15)] == ["327"]

    # 7:55: Stunde beginnt -> Zustand "on" (Home Assistant schaltet selbst um)
    freezer.move_to("2026-12-07 07:55:00+01:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get(KALENDER).state == "on"

    # 8:42 in der Pause: laufende Stunde ist vorbei, nächste kommt -> weiter heizen
    freezer.move_to("2026-12-07 08:42:00+01:00")
    assert [t["start"] for t in await termine(hass, 15)] == ["2026-12-07T08:45:00+01:00"]



async def test_automatisierung_aus_readme(hass, freezer):
    """Liest die Automatisierung direkt aus dem README und prüft ihre Vorlagen
    mit dem echten Vorlagen-System von Home Assistant."""
    from pathlib import Path

    import yaml

    from homeassistant.helpers.template import Template

    readme = (Path(__file__).parents[1] / "README.md").read_text()
    text = "alias: Room 327" + readme.split("```yaml\nalias: Room 327")[1].split("```")[0]
    variablen = yaml.safe_load(text)["actions"][1]["variables"]

    def ziel(orte):
        termine = [{"location": ort} for ort in orte]
        events_327 = Template(variablen["events_327"], hass).async_render(
            {"events": termine})
        return Template(variablen["target_temp"], hass).async_render(
            {"events_327": events_327})

    assert ziel(["327"]) == 20
    assert ziel(["327, 328"]) == 20
    assert ziel(["327 Physik 2"]) == 20
    assert ziel(["3270"]) == 14
    assert ziel(["112"]) == 14
    assert ziel([]) == 14


async def test_alte_termine_bleiben_bei_fehler(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-07 07:30:00+01:00")
    with patch(HOLEN, return_value=STUNDEN):
        await einrichten(hass)

    with patch(HOLEN, side_effect=ConnectionError("kein Internet")) as holen:
        freezer.move_to("2026-12-07 07:50:00+01:00")
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)
        assert holen.call_count == 1

    assert len(await termine(hass, 15)) == 1


async def test_ganze_automatisierung(hass, freezer):
    """Komplette Automatisierung aus dem README mit simuliertem Thermostat."""
    from pathlib import Path

    from pytest_homeassistant_custom_component.common import async_mock_service
    import yaml

    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-07 07:30:00+01:00")

    readme = (Path(__file__).parents[1] / "README.md").read_text()
    text = "alias: Room 327" + readme.split("```yaml\nalias: Room 327")[1].split("```")[0]
    automatisierung = yaml.safe_load(text)

    # Simuliertes Thermostat: steht auf 14 °C
    hass.states.async_set("climate.trv_1_raum_327", "heat", {"temperature": 14})
    befehle = async_mock_service(hass, "climate", "set_temperature")

    with patch(HOLEN, return_value=STUNDEN):
        await einrichten(hass)
        assert await async_setup_component(
            hass, "automation", {"automation": [automatisierung]})
        await hass.async_block_till_done()

        async def minute(uhrzeit):
            freezer.move_to(f"2026-12-07 {uhrzeit}:00+01:00")
            async_fire_time_changed(hass, dt_util.utcnow())
            await hass.async_block_till_done()

        await minute("07:31")   # Stunde erst um 7:55 -> bleibt 14 °C
        assert befehle == []

        await minute("07:41")   # 14 Minuten vorher -> heizen
        assert befehle[-1].data["temperature"] == 20

        # Thermostat hat jetzt 20 °C -> keine weiteren Befehle (Batterie!)
        hass.states.async_set("climate.trv_1_raum_327", "heat", {"temperature": 20})
        await minute("07:42")
        await minute("08:42")   # Pause zwischen den Stunden -> weiter 20 °C
        assert len(befehle) == 1

        await minute("09:31")   # Schluss in 327 (9:50 ist Raum 3270) -> absenken
        assert befehle[-1].data["temperature"] == 14
        assert len(befehle) == 2
