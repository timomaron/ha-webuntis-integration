"""Tests für webuntis.py – laufen ohne Internet und ohne echtes Konto."""

from datetime import datetime
from unittest.mock import MagicMock, patch

from custom_components.webuntis_stundenplan.webuntis import (
    ZEITZONE,
    WebUntis,
    datum_als_zahl,
    zeit_umrechnen,
)


def uhr(stunde, minute):
    """Kurzschreibweise: uhr(7, 55) = 7. Dezember 2026, 07:55 Uhr."""
    return datetime(2026, 12, 7, stunde, minute, tzinfo=ZEITZONE)


def test_zeit_umrechnen():
    assert zeit_umrechnen(20261207, 755) == uhr(7, 55)
    assert datum_als_zahl(uhr(7, 55).date()) == 20261207


def test_stunden_holen_mit_simuliertem_server():
    """Statt echtem WebUntis antwortet eine Attrappe (MagicMock)."""
    antworten = {
        "authenticate": {"sessionId": "ABC", "personType": 5, "personId": 42},
        "getTimetable": [
            {"date": 20261207, "startTime": 845, "endTime": 930,
             "su": [{"name": "PH", "longname": "Physik"}], "ro": [{"name": "327"}]},
            {"date": 20261207, "startTime": 755, "endTime": 840,
             "su": [{"name": "M"}], "ro": [{"name": "327"}, {"name": "328"}]},
            {"date": 20261207, "startTime": 950, "endTime": 1035, "code": "cancelled",
             "su": [{"name": "D"}], "ro": [{"name": "327"}]},
        ],
        "logout": None,
    }
    aufrufe = []

    def falscher_post(url, json, timeout):
        aufrufe.append(json["method"])
        antwort = MagicMock()
        antwort.json.return_value = {"result": antworten[json["method"]]}
        return antwort

    with patch("requests.Session.post", side_effect=falscher_post):
        stunden = WebUntis("server", "schule", "timo", "pw").stunden_holen(
            uhr(0, 0).date(), uhr(0, 0).date())

    assert aufrufe == ["authenticate", "getTimetable", "logout"]
    # sortiert, Entfall fehlt, langer Fachname wenn vorhanden
    assert stunden == [
        {"beginn": uhr(7, 55), "ende": uhr(8, 40), "fach": "M", "raum": "327, 328"},
        {"beginn": uhr(8, 45), "ende": uhr(9, 30), "fach": "Physik", "raum": "327"},
    ]


def test_fehler_von_webuntis():
    def falscher_post(url, json, timeout):
        antwort = MagicMock()
        antwort.json.return_value = {"error": {"code": -8504, "message": "bad credentials"}}
        return antwort

    with patch("requests.Session.post", side_effect=falscher_post):
        try:
            WebUntis("s", "s", "timo", "falsch").stunden_holen(uhr(0, 0).date(), uhr(0, 0).date())
        except Exception as fehler:
            assert "bad credentials" in str(fehler)
            assert fehler.code == -8504
        else:
            raise AssertionError("Fehler wurde nicht gemeldet")


def test_schulen_suchen():
    """Schulsuche mit simulierter Antwort im Format von schoolsearch.webuntis.com."""
    from custom_components.webuntis_stundenplan.webuntis import schulen_suchen

    antwort = MagicMock()
    antwort.json.return_value = {"result": {"schools": [{
        "displayName": "Testgymnasium", "address": "12345 Musterstadt",
        "server": "nessa.webuntis.com", "loginName": "test-gym",
        "serverUrl": "https://nessa.webuntis.com/WebUntis/?school=test-gym",
    }]}}
    with patch("requests.post", return_value=antwort) as post:
        schulen = schulen_suchen("Musterstadt")

    assert post.call_args.kwargs["json"]["method"] == "searchSchool"
    assert post.call_args.kwargs["json"]["params"] == [{"search": "Musterstadt"}]
    assert schulen == [{"name": "Testgymnasium", "adresse": "12345 Musterstadt",
                        "server": "nessa.webuntis.com", "schule": "test-gym"}]
