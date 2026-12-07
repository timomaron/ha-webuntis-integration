"""
webuntis.py – Holt den Stundenplan von WebUntis und rechnet damit.

Diese Datei hat NICHTS mit Home Assistant zu tun. Sie ist ganz normales
Python. Dadurch kannst du sie auch alleine im Terminal ausprobieren
(siehe ganz unten: "Zum Ausprobieren im Terminal").

Inhalt:
  1. Klasse WebUntis        -> spricht mit dem WebUntis-Server
  2. zeit_umrechnen()       -> macht aus 20261207 und 755 eine echte Uhrzeit
  3. bloecke_fuer_raum()    -> fasst Stunden in einem Raum zu Blöcken zusammen
  4. naechster_beginn()     -> wann beginnt der nächste Block?
  5. naechstes_ende()       -> wann endet der aktuelle/nächste Block?
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests  # Bibliothek für Internet-Anfragen (ist in Home Assistant schon dabei)

# Alle Uhrzeiten aus WebUntis sind deutsche Ortszeit.
ZEITZONE = ZoneInfo("Europe/Berlin")


class WebUntisFehler(Exception):
    """Eigener Fehlertyp, z. B. für "Passwort falsch"."""


# ---------------------------------------------------------------------------
# 1. Mit WebUntis sprechen
# ---------------------------------------------------------------------------
class WebUntis:
    """Verbindung zu einem WebUntis-Konto.

    WebUntis hat eine sogenannte JSON-RPC-Schnittstelle. Das heißt:
    Man schickt per POST eine kleine JSON-Nachricht an eine feste Adresse,
    und in der Nachricht steht, welche Funktion man aufrufen will, z. B.:

        {"id": "1", "method": "authenticate", "params": {...}, "jsonrpc": "2.0"}

    Die Antwort enthält entweder "result" (hat geklappt) oder "error".
    """

    def __init__(self, server, schule, benutzer, passwort):
        # Die Adresse, an die alle Anfragen gehen.
        # Beispiel: https://nessa.webuntis.com/WebUntis/jsonrpc.do?school=meine-schule
        self.url = f"https://{server}/WebUntis/jsonrpc.do?school={schule}"
        self.benutzer = benutzer
        self.passwort = passwort

    def _anfrage(self, sitzung, methode, parameter):
        """Schickt EINE Anfrage an WebUntis und gibt das Ergebnis zurück."""
        nachricht = {
            "id": "1",               # beliebige Nummer, WebUntis schickt sie zurück
            "method": methode,       # welche Funktion, z. B. "getTimetable"
            "params": parameter,     # Zusatzangaben für diese Funktion
            "jsonrpc": "2.0",        # Version des Protokolls, immer "2.0"
        }
        # POST-Anfrage abschicken. timeout=30: nach 30 Sekunden aufgeben.
        antwort = sitzung.post(self.url, json=nachricht, timeout=30)

        # Wenn der Server z. B. "404" oder "500" meldet -> Fehler auslösen
        antwort.raise_for_status()

        # Antwort von JSON-Text in ein Python-Dictionary umwandeln
        daten = antwort.json()

        # Hat WebUntis einen Fehler gemeldet? (z. B. falsches Passwort)
        if "error" in daten:
            raise WebUntisFehler(daten["error"].get("message", "unbekannter Fehler"))

        return daten["result"]

    def stunden_holen(self, von, bis):
        """Holt alle stattfindenden Stunden zwischen zwei Tagen.

        Ablauf: anmelden -> Stundenplan abrufen -> abmelden.

        Gibt eine Liste von Dictionaries zurück, sortiert nach Uhrzeit, z. B.:
            [{"beginn": datetime(...7:55), "ende": datetime(...8:40),
              "fach": "PH", "raeume": ["327"]}, ...]
        """
        # Eine "Session" merkt sich Cookies. WebUntis erkennt uns nach dem
        # Anmelden an einem Cookie namens JSESSIONID wieder.
        with requests.Session() as sitzung:

            # --- Schritt 1: Anmelden ---
            login = self._anfrage(
                sitzung,
                "authenticate",
                {
                    "user": self.benutzer,
                    "password": self.passwort,
                    "client": "ha-webuntis-integration",  # Name unseres Programms
                },
            )
            # Sitzungs-Cookie setzen, damit WebUntis weiß, dass wir angemeldet sind
            sitzung.cookies.set("JSESSIONID", login["sessionId"])

            try:
                # --- Schritt 2: Stundenplan abrufen ---
                # personType und personId sagen WebUntis, WESSEN Stundenplan
                # wir wollen: unseren eigenen (z. B. Typ 5 = Schüler).
                perioden = self._anfrage(
                    sitzung,
                    "getTimetable",
                    {
                        "options": {
                            "element": {
                                "id": login["personId"],
                                "type": login["personType"],
                            },
                            "startDate": datum_als_zahl(von),
                            "endDate": datum_als_zahl(bis),
                            # Wir wollen die NAMEN von Räumen und Fächern,
                            # nicht nur deren interne Nummern.
                            # Lehrkräfte fragen wir absichtlich nicht ab
                            # (Datensparsamkeit, siehe Projektarbeit Kap. 2.8).
                            "roomFields": ["name"],
                            "subjectFields": ["name"],
                        }
                    },
                )
            finally:
                # --- Schritt 3: Abmelden ---
                # "finally" läuft IMMER, auch wenn Schritt 2 einen Fehler hatte.
                # So bleibt nie eine Sitzung offen.
                try:
                    self._anfrage(sitzung, "logout", {})
                except Exception:
                    pass  # Wenn das Abmelden scheitert, ist das nicht schlimm.

        # --- Schritt 4: Antwort in eine einfache Liste umbauen ---
        # Eine Periode von WebUntis sieht etwa so aus:
        #   {"date": 20261207, "startTime": 755, "endTime": 840,
        #    "su": [{"name": "PH"}], "ro": [{"name": "327"}], "code": "cancelled"}
        stunden = []
        for periode in perioden:
            # Entfallene Stunden überspringen – da muss nicht geheizt werden.
            if periode.get("code") == "cancelled":
                continue

            stunden.append(
                {
                    "beginn": zeit_umrechnen(periode["date"], periode["startTime"]),
                    "ende": zeit_umrechnen(periode["date"], periode["endTime"]),
                    # "su" = subjects (Fächer), "ro" = rooms (Räume).
                    # Beides sind Listen, weil eine Stunde mehrere haben kann.
                    "fach": ", ".join(f["name"] for f in periode.get("su", [])),
                    "raeume": [r["name"] for r in periode.get("ro", [])],
                }
            )

        # Nach Beginn sortieren – WebUntis liefert die Stunden ungeordnet.
        stunden.sort(key=lambda stunde: stunde["beginn"])
        return stunden


# ---------------------------------------------------------------------------
# 2. Datum und Uhrzeit umrechnen
# ---------------------------------------------------------------------------
def datum_als_zahl(tag):
    """date(2026, 12, 7) -> 20261207  (so will WebUntis das Datum haben)"""
    return tag.year * 10000 + tag.month * 100 + tag.day


def zeit_umrechnen(datum, uhrzeit):
    """Macht aus WebUntis-Zahlen eine echte Uhrzeit.

    Beispiel: datum=20261207, uhrzeit=755  ->  7. Dezember 2026, 07:55 Uhr

    Rechentricks:
      20261207 // 10000       = 2026   (Jahr)
      20261207 // 100 % 100   = 12     (Monat)
      20261207 % 100          = 7      (Tag)
      755 // 100              = 7      (Stunde)
      755 % 100               = 55     (Minute)
    ( // ist Division ohne Rest, % ist der Rest )
    """
    return datetime(
        datum // 10000,
        datum // 100 % 100,
        datum % 100,
        uhrzeit // 100,
        uhrzeit % 100,
        tzinfo=ZEITZONE,
    )


# ---------------------------------------------------------------------------
# 3. Stunden zu Blöcken zusammenfassen
# ---------------------------------------------------------------------------
def bloecke_fuer_raum(stunden, raum, max_pause=timedelta(minutes=20)):
    """Fasst die Stunden EINES Raums zu Blöcken zusammen.

    Warum? Damit die Heizung nicht in jeder 5-Minuten-Pause absenkt.

    Beispiel für Raum 327 (max_pause = 20 Minuten):
        07:55-08:40 Physik  ┐  nur 5 Min Pause
        08:45-09:30 Physik  ┘  -> EIN Block 07:55-09:30
        11:45-12:30 Physik     2 Std 15 Min Pause -> NEUER Block 11:45-12:30

    Ergebnis: [{"beginn": 07:55, "ende": 09:30}, {"beginn": 11:45, "ende": 12:30}]
    """
    bloecke = []

    for stunde in stunden:
        # Stunden in anderen Räumen interessieren uns nicht.
        if raum not in stunde["raeume"]:
            continue

        # Gibt es schon einen Block, und ist die Pause bis zu dieser Stunde kurz?
        if bloecke and stunde["beginn"] - bloecke[-1]["ende"] <= max_pause:
            # Ja -> den letzten Block bis zum Ende dieser Stunde verlängern.
            # (max, falls sich Stunden überschneiden)
            bloecke[-1]["ende"] = max(bloecke[-1]["ende"], stunde["ende"])
        else:
            # Nein -> einen neuen Block anfangen.
            bloecke.append({"beginn": stunde["beginn"], "ende": stunde["ende"]})

    return bloecke


# ---------------------------------------------------------------------------
# 4. + 5. Zeitpunkte für die Automatisierung
# ---------------------------------------------------------------------------
def naechster_beginn(bloecke, jetzt):
    """Beginn des nächsten Blocks, der noch NICHT angefangen hat (oder None)."""
    for block in bloecke:
        if block["beginn"] > jetzt:
            return block["beginn"]
    return None  # heute/diese Woche kein Unterricht mehr in dem Raum


def naechstes_ende(bloecke, jetzt):
    """Ende des Blocks, der gerade läuft – sonst Ende des nächsten Blocks.

    Trick: Der erste Block, dessen Ende noch in der Zukunft liegt, ist
    entweder der laufende Block oder (wenn gerade keiner läuft) der nächste.
    """
    for block in bloecke:
        if block["ende"] > jetzt:
            return block["ende"]
    return None


# ---------------------------------------------------------------------------
# Zum Ausprobieren im Terminal (ohne Home Assistant):
#
#   pip install requests
#   python webuntis.py nessa.webuntis.com meine-schule benutzername
#
# Das Passwort wird verdeckt abgefragt.
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import getpass
    import sys

    if len(sys.argv) != 4:
        print("Aufruf: python webuntis.py SERVER SCHULE BENUTZER")
        sys.exit(1)

    server, schule, benutzer = sys.argv[1:]
    passwort = getpass.getpass("Passwort: ")

    heute = date.today()
    stunden = WebUntis(server, schule, benutzer, passwort).stunden_holen(
        heute, heute + timedelta(days=7)
    )

    for stunde in stunden:
        print(
            f"{stunde['beginn']:%a %d.%m. %H:%M}-{stunde['ende']:%H:%M}  "
            f"{stunde['fach']:<8}  Raum {', '.join(stunde['raeume'])}"
        )
