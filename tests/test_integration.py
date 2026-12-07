"""Tests der Integration in einem echten Home Assistant (WebUntis simuliert)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util

from custom_components.webuntis_stundenplan.api import (
    RawTimetable,
    WebUntisAuthError,
    WebUntisConnectionError,
)
from custom_components.webuntis_stundenplan.const import CONF_ROOMS, DOMAIN

FETCH = "custom_components.webuntis_stundenplan.api.WebUntisClient.fetch"


def period(pid, start, end, room="327", code=None, day=20261207):
    p = {
        "id": pid, "date": day, "startTime": start, "endTime": end,
        "su": [{"name": "PH", "longname": "Physik"}],
        "ro": [{"name": room, "longname": room}],
    }
    if code:
        p["code"] = code
    return p


RAW = RawTimetable(
    periods=[
        period(1, 755, 840),
        period(2, 845, 930),
        period(3, 950, 1035, room="112"),
        period(4, 1145, 1230),
        period(5, 1235, 1320, code="cancelled"),
    ],
    holidays=[{"name": "W", "longName": "Weihnachtsferien",
               "startDate": 20261221, "endDate": 20270105}],
)

DATA = {"server": "nessa.webuntis.com", "school": "gym-test",
        "username": "timo", "password": "geheim"}


@pytest.fixture
async def berlin(hass: HomeAssistant):
    await hass.config.async_set_time_zone("Europe/Berlin")


@pytest.fixture
def webuntis():
    """WebUntis für den ganzen Test simulieren."""
    with patch(FETCH, AsyncMock(return_value=RAW)) as mock:
        yield mock


async def setup_entry(hass, rooms=("327",)) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, options={CONF_ROOMS: list(rooms)},
                            unique_id="x")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def entity_id(hass, platform, key, entry):
    from homeassistant.helpers import entity_registry as er
    return er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{entry.entry_id}_{key}")


async def test_config_flow(hass: HomeAssistant, berlin) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    with patch(FETCH, AsyncMock(side_effect=WebUntisAuthError("bad"))):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"server": "nessa.webuntis.com", "school": "gym-test",
             "username": "timo", "password": "falsch"})
    assert result["errors"] == {"base": "invalid_auth"}

    with patch(FETCH, AsyncMock(return_value=RAW)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"server": "https://nessa.webuntis.com/WebUntis/?school=gym-test#/basic",
             "username": "timo", "password": "geheim"})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "rooms"

    with patch(FETCH, AsyncMock(return_value=RAW)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ROOMS: ["327"]})
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == DATA
    assert result["options"] == {CONF_ROOMS: ["327"]}


async def test_entities_follow_the_clock(hass: HomeAssistant, berlin, freezer, webuntis) -> None:
    freezer.move_to("2026-12-07 07:30:00+01:00")
    entry = await setup_entry(hass)

    occupied = entity_id(hass, "binary_sensor", "room_327_occupied", entry)
    next_start = entity_id(hass, "sensor", "room_327_next_start", entry)
    end = entity_id(hass, "sensor", "room_327_end", entry)
    calendar = entity_id(hass, "calendar", "calendar", entry)
    school_day = entity_id(hass, "binary_sensor", "school_day", entry)
    holiday = entity_id(hass, "binary_sensor", "holiday", entry)

    assert hass.states.get(occupied).state == "off"
    assert hass.states.get(next_start).state == "2026-12-07T06:55:00+00:00"
    assert hass.states.get(end).state == "2026-12-07T08:30:00+00:00"
    assert hass.states.get(school_day).state == "on"
    assert hass.states.get(holiday).state == "off"
    assert hass.states.get(calendar).state == "off"
    assert hass.states.get(calendar).attributes["location"] == "327"

    # 08:42 Uhr: kurze Pause zwischen zwei Stunden in 327 -> weiterhin belegt
    freezer.move_to("2026-12-07 08:42:00+01:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get(occupied).state == "on"
    assert hass.states.get(next_start).state == "2026-12-07T10:45:00+00:00"
    assert hass.states.get(end).state == "2026-12-07T08:30:00+00:00"

    # 12:40 Uhr: Stunde entfällt -> Raum frei, kein weiterer Block
    freezer.move_to("2026-12-07 12:40:00+01:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get(occupied).state == "off"
    assert hass.states.get(next_start).state == "unknown"

    # Kalender ohne entfallene Stunde
    events = await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": calendar, "start_date_time": "2026-12-07 00:00:00",
         "end_date_time": "2026-12-08 00:00:00"},
        blocking=True, return_response=True)
    assert len(events[calendar]["events"]) == 4


async def test_keeps_last_timetable_when_offline(
    hass: HomeAssistant, berlin, freezer, webuntis
) -> None:
    freezer.move_to("2026-12-07 07:30:00+01:00")
    entry = await setup_entry(hass)
    occupied = entity_id(hass, "binary_sensor", "room_327_occupied", entry)

    webuntis.side_effect = WebUntisConnectionError("offline")
    webuntis.reset_mock()
    freezer.move_to("2026-12-07 08:00:00+01:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert webuntis.call_count == 1  # Abruf versucht und fehlgeschlagen
    assert hass.states.get(occupied).state == "on"


async def test_auth_error_starts_reauth(hass: HomeAssistant, berlin) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id="x")
    entry.add_to_hass(hass)
    with patch(FETCH, AsyncMock(side_effect=WebUntisAuthError("bad"))):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert flows and flows[0]["context"]["source"] == "reauth"


async def test_options_flow_reloads(hass: HomeAssistant, berlin, webuntis) -> None:
    entry = await setup_entry(hass, rooms=())
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_ROOMS: ["327", "112"], "max_gap": 10, "days_ahead": 7,
         "scan_interval": 15, "show_cancelled": True})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entity_id(hass, "binary_sensor", "room_112_occupied", entry)
