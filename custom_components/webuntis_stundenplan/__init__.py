"""WebUntis Stundenplan für Home Assistant.

Liest den eigenen WebUntis-Stundenplan und stellt ihn als Kalender,
Sensoren und Binärsensoren bereit. Die Heizlogik selbst bleibt in den
Automatisierungen von Home Assistant.
"""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import WebUntisConfigEntry, WebUntisCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.CALENDAR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: WebUntisConfigEntry) -> bool:
    coordinator = WebUntisCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.start_minute_tick())
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WebUntisConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: WebUntisConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
