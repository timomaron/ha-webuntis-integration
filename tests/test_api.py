"""Tests des WebUntis-Clients mit simulierten Serverantworten."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import importlib.util
import sys

import pytest

PKG = Path(__file__).parents[1] / "custom_components" / "webuntis_stundenplan"
_spec = importlib.util.spec_from_file_location("webuntis_api_test", PKG / "api.py")
api = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = api
_spec.loader.exec_module(api)


class FakeResponse:
    def __init__(self, data, status=200):
        self._data, self.status = data, status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self, content_type=None):
        return self._data


class FakeSession:
    """Beantwortet JSON-RPC-Aufrufe nach Methodenname."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def post(self, url, params, json, headers, timeout):
        self.calls.append((url, params, json, headers))
        answer = self.answers[json["method"]]
        if isinstance(answer, FakeResponse):
            return answer
        return FakeResponse({"jsonrpc": "2.0", "id": json["id"], **answer})


def client(answers):
    session = FakeSession(answers)
    return session, api.WebUntisClient(session, "nessa.webuntis.com", "gym-test", "timo", "pw")


async def test_fetch_flow():
    session, c = client({
        "authenticate": {"result": {"sessionId": "S1", "personType": 5, "personId": 42}},
        "getTimetable": {"result": [{"id": 1}]},
        "getHolidays": {"result": [{"id": 2}]},
        "logout": {"result": None},
    })
    raw = await c.fetch(date(2026, 12, 7), date(2026, 12, 14))
    assert raw.periods == [{"id": 1}] and raw.holidays == [{"id": 2}]
    methods = [call[2]["method"] for call in session.calls]
    assert methods == ["authenticate", "getTimetable", "getHolidays", "logout"]
    url, params, body, headers = session.calls[1]
    assert url == "https://nessa.webuntis.com/WebUntis/jsonrpc.do"
    assert params == {"school": "gym-test"}
    assert headers["Cookie"] == "JSESSIONID=S1"
    opts = body["params"]["options"]
    assert opts["element"] == {"id": 42, "type": 5}
    assert (opts["startDate"], opts["endDate"]) == (20261207, 20261214)
    assert "teacherFields" not in opts  # Datensparsamkeit


async def test_logout_even_if_timetable_fails():
    session, c = client({
        "authenticate": {"result": {"sessionId": "S1", "personType": 5, "personId": 42}},
        "getTimetable": {"error": {"code": -7004, "message": "no allowed date"}},
        "logout": {"result": None},
    })
    with pytest.raises(api.WebUntisError, match="no allowed date"):
        await c.fetch(date(2026, 12, 7), date(2026, 12, 14))
    assert session.calls[-1][2]["method"] == "logout"


async def test_holiday_error_is_ignored():
    _, c = client({
        "authenticate": {"result": {"sessionId": "S1", "personType": 5, "personId": 42}},
        "getTimetable": {"result": []},
        "getHolidays": {"error": {"code": -8509, "message": "no right"}},
        "logout": {"result": None},
    })
    raw = await c.fetch(date(2026, 12, 7), date(2026, 12, 7))
    assert raw.holidays == []


@pytest.mark.parametrize(
    ("answer", "exc"),
    [
        ({"error": {"code": -8504, "message": "bad credentials"}}, api.WebUntisAuthError),
        ({"error": {"code": -8500, "message": "invalid schoolname"}}, api.WebUntisAuthError),
        (FakeResponse({}, status=503), api.WebUntisConnectionError),
        (FakeResponse("kein json"), api.WebUntisError),
    ],
)
async def test_login_errors(answer, exc):
    _, c = client({"authenticate": answer})
    with pytest.raises(exc):
        await c.login()


async def test_account_without_timetable():
    session, c = client({
        "authenticate": {"result": {"sessionId": "S1", "personType": 0, "personId": 0}},
        "logout": {"result": None},
    })
    with pytest.raises(api.WebUntisNoTimetableError):
        await c.login()
    assert session.calls[-1][2]["method"] == "logout"
