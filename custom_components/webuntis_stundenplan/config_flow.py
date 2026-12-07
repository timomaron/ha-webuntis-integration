"""Einrichtung über die Benutzeroberfläche."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import dt as dt_util

from .api import (
    WebUntisAuthError,
    WebUntisClient,
    WebUntisConnectionError,
    WebUntisError,
    WebUntisNoTimetableError,
    normalize_server,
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
)
from .timetable import known_rooms, parse_lessons

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SERVER): TextSelector(),
        vol.Optional(CONF_SCHOOL): TextSelector(),
        vol.Required(CONF_USERNAME): TextSelector(),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


async def _validate(
    hass: HomeAssistant, data: dict[str, Any]
) -> tuple[dict[str, str], list[str]]:
    """Anmelden und Stundenplan testweise laden.

    Gibt (Fehler, gefundene Räume) zurück.
    """
    client = WebUntisClient(
        async_get_clientsession(hass),
        data[CONF_SERVER],
        data[CONF_SCHOOL],
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
    )
    today = dt_util.now().date()
    try:
        raw = await client.fetch(today, today + timedelta(days=14))
    except WebUntisAuthError:
        return {"base": "invalid_auth"}, []
    except WebUntisNoTimetableError:
        return {"base": "no_timetable"}, []
    except WebUntisConnectionError:
        return {"base": "cannot_connect"}, []
    except WebUntisError as err:
        LOGGER.warning("WebUntis-Fehler bei der Einrichtung: %s", err)
        return {"base": "unknown"}, []
    return {}, known_rooms(parse_lessons(raw.periods, dt_util.get_default_time_zone()))


class WebUntisConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._rooms: list[str] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            server, school_from_url = normalize_server(user_input[CONF_SERVER])
            school = (user_input.get(CONF_SCHOOL) or school_from_url or "").strip()
            if not server:
                errors[CONF_SERVER] = "invalid_server"
            elif not school:
                errors[CONF_SCHOOL] = "school_required"
            else:
                data = {
                    CONF_SERVER: server,
                    CONF_SCHOOL: school,
                    CONF_USERNAME: user_input[CONF_USERNAME].strip(),
                    CONF_PASSWORD: user_input[CONF_PASSWORD],
                }
                await self.async_set_unique_id(
                    f"{server}_{school}_{data[CONF_USERNAME]}".lower()
                )
                self._abort_if_unique_id_configured()
                errors, self._rooms = await _validate(self.hass, data)
                if not errors:
                    self._data = data
                    return await self.async_step_rooms()

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_rooms(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Räume auswählen, für die Sensoren angelegt werden."""
        if user_input is not None:
            return self.async_create_entry(
                title=f"{self._data[CONF_USERNAME]} ({self._data[CONF_SCHOOL]})",
                data=self._data,
                options={CONF_ROOMS: user_input.get(CONF_ROOMS, [])},
            )
        return self.async_show_form(
            step_id="rooms",
            data_schema=vol.Schema(
                {vol.Optional(CONF_ROOMS, default=[]): _room_selector(self._rooms)}
            ),
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            data = {**entry.data, CONF_PASSWORD: user_input[CONF_PASSWORD]}
            errors, _ = await _validate(self.hass, data)
            if not errors:
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    )
                }
            ),
            description_placeholders={"username": entry.data[CONF_USERNAME]},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return WebUntisOptionsFlow()


def _room_selector(rooms: list[str]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=rooms,
            multiple=True,
            custom_value=True,
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


def _number(minimum: int, maximum: int, unit: str) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=1,
            mode=NumberSelectorMode.BOX,
            unit_of_measurement=unit,
        )
    )


class WebUntisOptionsFlow(OptionsFlow):
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_ROOMS] = [
                r.strip() for r in user_input.get(CONF_ROOMS, []) if r.strip()
            ]
            for key in (CONF_DAYS_AHEAD, CONF_SCAN_INTERVAL, CONF_MAX_GAP):
                user_input[key] = int(user_input[key])
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        selected = list(options.get(CONF_ROOMS, []))
        rooms = selected[:]
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is not None and coordinator.data is not None:
            rooms = sorted(set(rooms) | set(known_rooms(coordinator.data.lessons)))

        schema = vol.Schema(
            {
                vol.Optional(CONF_ROOMS, default=selected): _room_selector(rooms),
                vol.Required(
                    CONF_MAX_GAP, default=options.get(CONF_MAX_GAP, DEFAULT_MAX_GAP)
                ): _number(0, 120, "min"),
                vol.Required(
                    CONF_DAYS_AHEAD,
                    default=options.get(CONF_DAYS_AHEAD, DEFAULT_DAYS_AHEAD),
                ): _number(1, 28, "d"),
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): _number(5, 240, "min"),
                vol.Required(
                    CONF_SHOW_CANCELLED,
                    default=options.get(CONF_SHOW_CANCELLED, DEFAULT_SHOW_CANCELLED),
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
