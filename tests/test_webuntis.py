"""Tests für webuntis.py – laufen ohne Internet und ohne echtes Konto."""

from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from custom_components.webuntis_stundenplan.webuntis import (
    ZEITZONE,
    WebUntis,
    bloecke_fuer_raum,
    naechster_beginn,
    naechstes_ende,
    zeit_umrechnen,
)


def uhr(stunde, minute):
    """Kurzschreibweise: uhr(7, 55) = 7. Dezember 2026, 07:55 Uhr."""
    return datetime(2026, 12, 7, stunde, minute, tzinfo=ZEITZONE)


def stunde(von, bis, raum="327"):
    return {"beginn": von, "ende": bis, "fach": "PH", "raeume": [raum]}


# Beispiel-Stundenplan
STUNDEN = [
    stunde(uhr(7, 55), uhr(8, 40)),
    stunde(uhr(8, 45), uhr(9, 30)),            # 5 Min Pause -> selber Block
    stunde(uhr(9, 50), uhr(10, 35), "112"),    # anderer Raum
    stunde(uhr(11, 45), uhr(12, 30)),          # lange Pause -> neuer Block
]


def test_zeit_umrechnen():
    assert zeit_umrechnen(20261207, 755) == uhr(7, 55)


def test_bloecke():
    bloecke = bloecke_fuer_raum(STUNDEN, "327")
    assert bloecke == [
        {"beginn": uhr(7, 55), "ende": uhr(9, 30)},
        {"beginn": uhr(11, 45), "ende": uhr(12, 30)},
    ]
    # Ohne erlaubte Pause wird nichts zusammengefasst
    assert len(bloecke_fuer_raum(STUNDEN, "327", timedelta(0))) == 3


def test_beginn_und_ende():
    bloecke = bloecke_fuer_raum(STUNDEN, "327")
    # Vor der Schule
    assert naechster_beginn(bloecke, uhr(7, 0)) == uhr(7, 55)
    assert naechstes_ende(bloecke, uhr(7, 0)) == uhr(9, 30)
    # Mitten in der Pause um 8:42 -> Block läuft noch
    assert naechster_beginn(bloecke, uhr(8, 42)) == uhr(11, 45)
    assert naechstes_ende(bloecke, uhr(8, 42)) == uhr(9, 30)
    # Nach Schulschluss
    assert naechster_beginn(bloecke, uhr(13, 0)) is None
    assert naechstes_ende(bloecke, uhr(13, 0)) is None


def test_stunden_holen_mit_simuliertem_server():
    """Statt echtem WebUntis antwortet eine Attrappe (MagicMock)."""
    antworten = {
        "authenticate": {"sessionId": "ABC", "personType": 5, "personId": 42},
        "getTimetable": [
            {"date": 20261207, "startTime": 845, "endTime": 930,
             "su": [{"name": "PH"}], "ro": [{"name": "327"}]},
            {"date": 20261207, "startTime": 755, "endTime": 840,
             "su": [{"name": "M"}], "ro": [{"name": "327"}]},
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
    assert [s["fach"] for s in stunden] == ["M", "PH"]  # sortiert, Entfall fehlt
    assert stunden[0]["raeume"] == ["327"]
