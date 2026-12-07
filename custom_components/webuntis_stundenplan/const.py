"""Konstanten der Integration."""

from __future__ import annotations

import logging

DOMAIN = "webuntis_stundenplan"
LOGGER = logging.getLogger(__package__)

CONF_SERVER = "server"
CONF_SCHOOL = "school"

# Optionen
CONF_ROOMS = "rooms"
CONF_DAYS_AHEAD = "days_ahead"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_MAX_GAP = "max_gap"
CONF_SHOW_CANCELLED = "show_cancelled"

DEFAULT_DAYS_AHEAD = 7
DEFAULT_SCAN_INTERVAL = 15  # Minuten
DEFAULT_MAX_GAP = 20  # Minuten
DEFAULT_SHOW_CANCELLED = False

# Wie lange der zuletzt geladene Stundenplan weiter genutzt wird, wenn
# WebUntis oder das Internet ausfällt (Kapitel 5.3 der Projektarbeit).
STALE_DATA_MAX_AGE_HOURS = 24
