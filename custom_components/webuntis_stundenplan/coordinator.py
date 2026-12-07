"""Regelmäßiger Abruf des Stundenplans."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    WebUntisAuthError,
    WebUntisClient,
    WebUntisConnectionError,
    WebUntisError,
    WebUntisNoTimetableError,
)
from .const import (
    CONF_DAYS_AHEAD,
    CONF_MAX_GAP,
    CONF_ROOMS,
    CONF_SCAN_INTERVAL,
    CONF_SCHOOL,
    CONF_SERVER,
    CONF_SHOW_CANCELLED,
    DEFAULT_DAYS_AHEAD,
    DEFAULT_MAX_GAP,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SHOW_CANCELLED,
    DOMAIN,
    LOGGER,
    STALE_DATA_MAX_AGE_HOURS,
)
from .timetable import Holiday, Lesson, parse_holidays, parse_lessons

type WebUntisConfigEntry = ConfigEntry[WebUntisCoordinator]


@dataclass(frozen=True)
class TimetableData:
    lessons: list[Lesson]
    holidays: list[Holiday]
    fetched_at: datetime


class WebUntisCoordinator(DataUpdateCoordinator[TimetableData]):
    """Lädt den Stundenplan und benachrichtigt die Entitäten jede Minute."""

    config_entry: WebUntisConfigEntry

    def __init__(self, hass: HomeAssistant, entry: WebUntisConfigEntry) -> None:
        options = entry.options
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                minutes=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.client = WebUntisClient(
            async_get_clientsession(hass),
            entry.data[CONF_SERVER],
            entry.data[CONF_SCHOOL],
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
        )
        self.days_ahead: int = options.get(CONF_DAYS_AHEAD, DEFAULT_DAYS_AHEAD)
        self.max_gap = timedelta(minutes=options.get(CONF_MAX_GAP, DEFAULT_MAX_GAP))
        self.show_cancelled: bool = options.get(
            CONF_SHOW_CANCELLED, DEFAULT_SHOW_CANCELLED
        )
        self.rooms: list[str] = list(options.get(CONF_ROOMS, []))
        self._unsub_tick: CALLBACK_TYPE | None = None

    @callback
    def start_minute_tick(self) -> CALLBACK_TYPE:
        """Zustände jede volle Minute neu berechnen (Stundenbeginn/-ende)."""

        @callback
        def _tick(_now: datetime) -> None:
            if self.data is not None:
                self.async_update_listeners()

        self._unsub_tick = async_track_time_change(self.hass, _tick, second=0)
        return self._unsub_tick

    async def _async_update_data(self) -> TimetableData:
        today = dt_util.now().date()
        try:
            raw = await self.client.fetch(
                today - timedelta(days=1), today + timedelta(days=self.days_ahead)
            )
        except WebUntisAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except WebUntisNoTimetableError as err:
            raise UpdateFailed(str(err)) from err
        except (WebUntisConnectionError, WebUntisError) as err:
            # Bei Ausfall von Internet/WebUntis mit dem letzten Stand weiterarbeiten,
            # damit die Heizungssteuerung nicht sofort stehen bleibt.
            if self.data is not None and dt_util.utcnow() - self.data.fetched_at < (
                timedelta(hours=STALE_DATA_MAX_AGE_HOURS)
            ):
                LOGGER.warning(
                    "WebUntis nicht erreichbar (%s), nutze Stundenplan vom %s",
                    err,
                    dt_util.as_local(self.data.fetched_at).strftime("%d.%m. %H:%M"),
                )
                return self.data
            raise UpdateFailed(f"WebUntis nicht erreichbar: {err}") from err

        tz = dt_util.get_default_time_zone()
        return TimetableData(
            lessons=parse_lessons(raw.periods, tz),
            holidays=parse_holidays(raw.holidays),
            fetched_at=dt_util.utcnow(),
        )
