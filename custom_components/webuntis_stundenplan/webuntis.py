"""
webuntis.py – Holt den Stundenplan von WebUntis.

Diese Datei hat NICHTS mit Home Assistant zu tun. Sie ist ganz normales
Python. Dadurch kannst du sie auch alleine im Terminal ausprobieren
(siehe ganz unten: "Zum Ausprobieren im Terminal").

Inhalt:
  0. schulen_suchen()     -> findet Server und Login-Namen einer Schule
  1. Klasse WebUntis      -> spricht mit dem WebUntis-Server
  2. datum_als_zahl()     -> macht aus einem Datum die Zahl 20261207
  3. zeit_umrechnen()     -> macht aus 20261207 und 755 eine echte Uhrzeit
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests  # Bibliothek für Internet-Anfragen (ist in Home Assistant schon dabei)

# Alle Uhrzeiten aus WebUntis sind deutsche Ortszeit.
ZEITZONE = ZoneInfo("Europe/Berlin")


class WebUntisFehler(Exception):
    """Eigener Fehlertyp für Fehlermeldungen von WebUntis.

    Neben dem Text merken wir uns den Fehlercode von WebUntis. Daran erkennt
    das Einrichtungsfenster (config_flow.py), WAS falsch ist:
        -8500 = Schulname falsch
        -8504 = Benutzername oder Passwort falsch
    """

    def __init__(self, nachricht, code=None):
        super().__init__(nachricht)  # Text wie bei einer normalen Exception
        self.code = code


# ---------------------------------------------------------------------------
# 0. Schule suchen
# ---------------------------------------------------------------------------
# Jede Schule liegt bei WebUntis auf einem bestimmten Server (z. B.
# "nessa.webuntis.com") und hat einen internen Login-Namen. Beides muss man
# nicht selbst herausfinden: WebUntis hat eine öffentliche Schulsuche, die
# auch die Untis-App benutzt. Man schickt einen Suchtext wie "Waltrop" und
# bekommt alle passenden Schulen mit Server und Login-Namen zurück.
SCHULSUCHE_URL = "https://schoolsearch.webuntis.com/schoolquery2"


def schulen_suchen(suchtext):
    """Sucht Schulen bei WebUntis.

    Gibt eine Liste zurück, z. B.:
        [{"name": "Theodor-Heuss-Gymnasium", "adresse": "45731 Waltrop, ...",
          "server": "nessa.webuntis.com", "schule": "thg-waltrop"}, ...]

    Bei zu vielen Treffern meldet WebUntis einen Fehler (WebUntisFehler),
    dann muss der Suchtext genauer sein.
    """
    nachricht = {
        "id": "1",
        "method": "searchSchool",
        "params": [{"search": suchtext}],
        "jsonrpc": "2.0",
    }
    antwort = requests.post(SCHULSUCHE_URL, json=nachricht, timeout=30)
    antwort.raise_for_status()
    daten = antwort.json()

    if "error" in daten:
        fehler = daten["error"]
        raise WebUntisFehler(
            fehler.get("message", "unbekannter Fehler"), fehler.get("code")
        )

    schulen = []
    for schule in daten["result"]["schools"]:
        schulen.append(
            {
                "name": schule.get("displayName", ""),
                "adresse": schule.get("address", ""),
                "server": schule["server"],      # z. B. "nessa.webuntis.com"
                "schule": schule["loginName"],   # interner Login-Name der Schule
            }
        )
    return schulen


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
            fehler = daten["error"]
            raise WebUntisFehler(
                fehler.get("message", "unbekannter Fehler"), fehler.get("code")
            )

        return daten["result"]

    def stunden_holen(self, von, bis):
        """Holt alle stattfindenden Stunden zwischen zwei Tagen.

        Ablauf: anmelden -> Stundenplan abrufen -> abmelden.

        Gibt eine Liste von Dictionaries zurück, sortiert nach Uhrzeit, z. B.:
            [{"beginn": datetime(...7:55), "ende": datetime(...8:40),
              "fach": "Physik", "raum": "327"}, ...]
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
                            "subjectFields": ["name", "longname"],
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
        #    "su": [{"name": "PH", "longname": "Physik"}],
        #    "ro": [{"name": "327"}], "code": "cancelled"}
        stunden = []
        for periode in perioden:
            # Entfallene Stunden überspringen – da muss nicht geheizt werden.
            if periode.get("code") == "cancelled":
                continue

            # "su" = subjects (Fächer), "ro" = rooms (Räume).
            # Beides sind Listen, weil eine Stunde mehrere haben kann.
            faecher = periode.get("su", [])
            raeume = periode.get("ro", [])

            stunden.append(
                {
                    "beginn": zeit_umrechnen(periode["date"], periode["startTime"]),
                    "ende": zeit_umrechnen(periode["date"], periode["endTime"]),
                    # Langer Fachname, z. B. "Physik" (falls vorhanden, sonst "PH")
                    "fach": ", ".join(f.get("longname") or f["name"] for f in faecher)
                    or "Unterricht",
                    # Raum, z. B. "327". Bei mehreren Räumen: "327, 328"
                    "raum": ", ".join(r["name"] for r in raeume),
                }
            )

        # Nach Beginn sortieren – WebUntis liefert die Stunden ungeordnet.
        stunden.sort(key=lambda stunde: stunde["beginn"])
        return stunden


# ---------------------------------------------------------------------------
# 2. + 3. Datum und Uhrzeit umrechnen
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
# Zum Ausprobieren im Terminal (ohne Home Assistant).
# Im Hauptordner des Repositorys ausführen:
#
#   pip install requests
#   python -m custom_components.webuntis_stundenplan.webuntis suche Waltrop
#   python -m custom_components.webuntis_stundenplan.webuntis SERVER SCHULE BENUTZER
#
# Der erste Befehl sucht die Schule und zeigt Server und Login-Namen an.
# Der zweite zeigt mit diesen Angaben deinen Stundenplan.
#
# Warum "python -m ..." und nicht "python webuntis.py"? Im selben Ordner liegt
# unsere Datei calendar.py. Python hat aber auch ein eingebautes Modul namens
# "calendar", das requests im Hintergrund benutzt. Startet man das Skript
# direkt aus diesem Ordner, würde Python versehentlich UNSERE calendar.py laden.
#
# Das Passwort wird verdeckt abgefragt.
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import getpass
    import sys

    # Schule suchen:  python -m ...webuntis suche Waltrop
    if len(sys.argv) >= 3 and sys.argv[1] == "suche":
        for schule in schulen_suchen(" ".join(sys.argv[2:])):
            print(f"{schule['name']} ({schule['adresse']})")
            print(f"    server: {schule['server']}   schule: {schule['schule']}")
        sys.exit(0)

    if len(sys.argv) != 4:
        print("Schule suchen:      python -m custom_components.webuntis_stundenplan.webuntis suche SUCHTEXT")
        print("Stundenplan testen: python -m custom_components.webuntis_stundenplan.webuntis SERVER SCHULE BENUTZER")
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
            f"Raum {stunde['raum']:<6}  {stunde['fach']}"
        )
