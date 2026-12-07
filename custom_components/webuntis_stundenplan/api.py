"""Minimaler Client für die JSON-RPC-Schnittstelle von WebUntis.

Diese Datei importiert bewusst nichts aus Home Assistant, damit sie sich
auch eigenständig (z. B. mit scripts/probe.py) testen lässt.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import itertools
from typing import Any
from urllib.parse import parse_qs, urlparse

import aiohttp

CLIENT_NAME = "ha-webuntis-integration"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)

# Fehlercodes der WebUntis-JSON-RPC-Schnittstelle
ERR_BAD_CREDENTIALS = -8504
ERR_NOT_AUTHENTICATED = -8520
ERR_NO_RIGHT = -8509
ERR_INVALID_SCHOOL = -8500


class WebUntisError(Exception):
    """Allgemeiner Fehler bei der Kommunikation mit WebUntis."""


class WebUntisAuthError(WebUntisError):
    """Zugangsdaten falsch oder Sitzung abgelaufen."""


class WebUntisConnectionError(WebUntisError):
    """WebUntis ist nicht erreichbar (Netzwerk, DNS, Timeout, HTTP-Fehler)."""


class WebUntisNoTimetableError(WebUntisError):
    """Das Konto hat keinen eigenen Stundenplan (z. B. Elternkonto)."""


@dataclass(frozen=True)
class LoginInfo:
    """Ergebnis der Anmeldung."""

    session_id: str
    person_type: int
    person_id: int


@dataclass(frozen=True)
class RawTimetable:
    """Unverarbeitete Antwort von WebUntis."""

    periods: list[dict[str, Any]]
    holidays: list[dict[str, Any]]


def normalize_server(value: str) -> tuple[str, str | None]:
    """Server aus einer Eingabe oder einer kopierten Login-URL lesen.

    Gibt (Hostname, Schulname oder None) zurück. Beispiele:
    "nessa.webuntis.com" -> ("nessa.webuntis.com", None)
    "https://nessa.webuntis.com/WebUntis/?school=abc#/basic/login"
        -> ("nessa.webuntis.com", "abc")
    """
    value = value.strip()
    if "://" not in value:
        value = "https://" + value
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    school = parse_qs(parsed.query).get("school", [None])[0]
    return host, school


def to_untis_date(day: date) -> int:
    """date -> 20261207."""
    return day.year * 10000 + day.month * 100 + day.day


class WebUntisClient:
    """Liest den eigenen Stundenplan eines WebUntis-Kontos (nur lesend)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        server: str,
        school: str,
        username: str,
        password: str,
    ) -> None:
        self._session = session
        self._server = server
        self._school = school
        self._username = username
        self._password = password
        self._ids = itertools.count(1)

    @property
    def _url(self) -> str:
        return f"https://{self._server}/WebUntis/jsonrpc.do"

    async def _rpc(
        self, method: str, params: dict[str, Any] | None, session_id: str | None
    ) -> Any:
        payload = {
            "id": str(next(self._ids)),
            "method": method,
            "params": params or {},
            "jsonrpc": "2.0",
        }
        headers = {"Accept": "application/json"}
        if session_id:
            headers["Cookie"] = f"JSESSIONID={session_id}"
        try:
            async with self._session.post(
                self._url,
                params={"school": self._school},
                json=payload,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    raise WebUntisConnectionError(f"HTTP {resp.status} von WebUntis")
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise WebUntisConnectionError(str(err)) from err
        except ValueError as err:  # keine gültige JSON-Antwort
            raise WebUntisConnectionError("Ungültige Antwort von WebUntis") from err

        if not isinstance(data, dict):
            raise WebUntisError("Unerwartete Antwort von WebUntis")
        if error := data.get("error"):
            code = error.get("code")
            message = error.get("message", "unbekannter Fehler")
            if code in (ERR_BAD_CREDENTIALS, ERR_NOT_AUTHENTICATED):
                raise WebUntisAuthError(message)
            if code == ERR_INVALID_SCHOOL:
                raise WebUntisAuthError(f"Schulname ungültig: {message}")
            raise WebUntisError(f"{message} (Code {code})")
        return data.get("result")

    async def login(self) -> LoginInfo:
        result = await self._rpc(
            "authenticate",
            {
                "user": self._username,
                "password": self._password,
                "client": CLIENT_NAME,
            },
            None,
        )
        if not isinstance(result, dict) or "sessionId" not in result:
            raise WebUntisAuthError("Anmeldung fehlgeschlagen")
        person_type = result.get("personType") or 0
        person_id = result.get("personId") or 0
        if not person_type or not person_id:
            # Logout trotzdem, damit keine Sitzung offen bleibt
            await self.logout(result["sessionId"])
            raise WebUntisNoTimetableError(
                "Dieses Konto ist keiner Person mit eigenem Stundenplan zugeordnet"
            )
        return LoginInfo(result["sessionId"], person_type, person_id)

    async def logout(self, session_id: str) -> None:
        try:
            await self._rpc("logout", {}, session_id)
        except WebUntisError:
            pass  # Sitzung läuft ohnehin ab

    async def fetch(self, start: date, end: date) -> RawTimetable:
        """Anmelden, Stundenplan und Ferien laden, abmelden."""
        login = await self.login()
        try:
            periods = await self._rpc(
                "getTimetable",
                {
                    "options": {
                        "element": {"id": login.person_id, "type": login.person_type},
                        "startDate": to_untis_date(start),
                        "endDate": to_untis_date(end),
                        "showLsText": True,
                        "showSubstText": True,
                        "showInfo": True,
                        # Datensparsamkeit: keine Lehrkräfte, keine Klassen
                        "roomFields": ["name", "longname"],
                        "subjectFields": ["name", "longname"],
                    }
                },
                login.session_id,
            )
            try:
                holidays = await self._rpc("getHolidays", {}, login.session_id)
            except WebUntisError:
                holidays = []  # Ferien sind optional
        finally:
            await self.logout(login.session_id)
        return RawTimetable(periods or [], holidays or [])
