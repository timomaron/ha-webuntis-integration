"""
webuntis.py – Holt den Stundenplan von WebUntis.

Diese Datei ist ganz normales Python und hat nichts mit Home Assistant zu tun.

So spricht man mit WebUntis:
  Man schickt eine kleine Nachricht (im JSON-Format) an eine Adresse.
  In der Nachricht steht, was WebUntis tun soll ("method") und mit welchen
  Angaben ("params"). WebUntis antwortet mit "result" (hat geklappt)
  oder mit "error" (Fehler, z. B. falsches Passwort).

Die anderen Dateien benutzen nur zwei Funktionen:
  schulen_suchen()  -> findet Server und Login-Namen einer Schule
  stunden_holen()   -> holt deinen Stundenplan
"""

from datetime import datetime

import requests  # Bibliothek für Internet-Anfragen (ist in Home Assistant dabei)


def anfrage(adresse, methode, parameter, sitzung=""):
    """Schickt EINE Nachricht an WebUntis und gibt das Ergebnis zurück.

    'sitzung' ist die Sitzungsnummer, die man beim Anmelden bekommt.
    Sie wird als Cookie mitgeschickt, daran erkennt WebUntis uns wieder.
    """
    nachricht = {
        "id": "1",
        "method": methode,
        "params": parameter,
        "jsonrpc": "2.0",
    }
    antwort = requests.post(
        adresse,
        json=nachricht,
        cookies={"JSESSIONID": sitzung},
        timeout=30,  # nach 30 Sekunden ohne Antwort aufgeben
    )
    daten = antwort.json()  # Antwort in ein Python-Dictionary umwandeln

    # Hat WebUntis einen Fehler gemeldet? Dann hier abbrechen.
    if "error" in daten:
        raise Exception(daten["error"]["message"])

    return daten["result"]


def schulen_suchen(suchtext):
    """Sucht Schulen über die öffentliche Schulsuche von WebUntis.

    Gibt eine Liste zurück, z. B.:
        [{"name": "Gymnasium Musterstadt", "adresse": "12345 Musterstadt",
          "server": "nessa.webuntis.com", "schule": "gym-musterstadt"}]

    Bei zu vielen Treffern meldet WebUntis einen Fehler.
    """
    ergebnis = anfrage(
        "https://schoolsearch.webuntis.com/schoolquery2",
        "searchSchool",
        [{"search": suchtext}],
    )

    schulen = []
    for schule in ergebnis["schools"]:
        schulen.append(
            {
                "name": schule["displayName"],
                "adresse": schule["address"],
                "server": schule["server"],     # z. B. "nessa.webuntis.com"
                "schule": schule["loginName"],  # interner Name der Schule
            }
        )
    return schulen


def stunden_holen(daten, von, bis):
    """Holt alle stattfindenden Stunden zwischen zwei Tagen.

    'daten' sind die Angaben aus dem Einrichtungsfenster:
        {"server": ..., "schule": ..., "benutzer": ..., "passwort": ...}

    Gibt eine Liste zurück, sortiert nach Uhrzeit, z. B.:
        [{"beginn": 07:55, "ende": 08:40, "fach": "Physik", "raum": "327"}]
    """
    adresse = (
        f"https://{daten['server']}/WebUntis/jsonrpc.do?school={daten['schule']}"
    )

    # --- 1. Anmelden ---
    # Wir bekommen eine Sitzungsnummer und unsere Nummer bei WebUntis zurück.
    login = anfrage(
        adresse,
        "authenticate",
        {
            "user": daten["benutzer"],
            "password": daten["passwort"],
            "client": "ha-webuntis-integration",
        },
    )
    sitzung = login["sessionId"]

    # --- 2. Stundenplan abrufen ---
    perioden = anfrage(
        adresse,
        "getTimetable",
        {
            "options": {
                # WESSEN Stundenplan: unser eigener
                "element": {"id": login["personId"], "type": login["personType"]},
                # Zeitraum. WebUntis will Daten als Zahl, z. B. 20261214
                "startDate": int(von.strftime("%Y%m%d")),
                "endDate": int(bis.strftime("%Y%m%d")),
                # Namen statt interner Nummern (Lehrkräfte fragen wir nicht ab)
                "roomFields": ["name"],
                "subjectFields": ["longname"],
            }
        },
        sitzung,
    )

    # --- 3. Abmelden ---
    anfrage(adresse, "logout", {}, sitzung)

    # --- 4. Stunden in eine einfache Liste umbauen ---
    # Eine Periode von WebUntis sieht etwa so aus:
    #   {"date": 20261214, "startTime": 755, "endTime": 840,
    #    "su": [{"longname": "Physik"}], "ro": [{"name": "327"}]}
    # "su" = subjects (Fächer), "ro" = rooms (Räume)
    stunden = []
    for periode in perioden:
        # Entfallene Stunden überspringen – da muss nicht geheizt werden.
        if periode.get("code") == "cancelled":
            continue

        # Erstes Fach und erster Raum. Fehlt etwas (z. B. bei einer Klausur
        # ohne Raum), nehmen wir den Ersatzwert hinter "or".
        fach = (periode.get("su") or [{"longname": "Unterricht"}])[0]["longname"]
        raum = (periode.get("ro") or [{"name": ""}])[0]["name"]

        stunden.append(
            {
                "beginn": zeitpunkt(periode["date"], periode["startTime"]),
                "ende": zeitpunkt(periode["date"], periode["endTime"]),
                "fach": fach,
                "raum": raum
            }
        )

    # Nach Beginn sortieren, WebUntis liefert die Stunden ungeordnet.
    stunden.sort(key=lambda stunde: stunde["beginn"])
    return stunden


def zeitpunkt(datum, uhrzeit):
    """Macht aus WebUntis-Zahlen eine echte Uhrzeit.

    Beispiel: 20261214 und 755  ->  14.12.2026, 07:55 Uhr

    Die Zeitzone fehlt hier noch. Die ergänzt calendar.py aus den
    Einstellungen von Home Assistant.
    """
    # Beide Zahlen zu einem Text zusammenkleben: "202612140755"
    # ":04" füllt die Uhrzeit vorne mit Nullen auf 4 Stellen auf (755 -> 0755).
    text = f"{datum}{uhrzeit:04}"
    # Den Text lesen: Jahr, Monat, Tag, Stunde, Minute
    return datetime.strptime(text, "%Y%m%d%H%M")
