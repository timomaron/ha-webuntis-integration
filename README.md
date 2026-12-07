# WebUntis Stundenplan für Home Assistant

Eine **einfache** Home-Assistant-Integration. Sie liest den eigenen
WebUntis-Stundenplan und erzeugt pro Raum zwei Sensoren mit Uhrzeiten.
Damit kann eine Automatisierung zum Beispiel die Heizung steuern.

Entstanden im MINT-Projektkurs *Zukunftsingenieur:innen*
(Projekt: automatische Heizungssteuerung eines Klassenraums).

> Die frühere, umfangreichere Version mit Einrichtungsmenü, Kalender und
> Ferien-Sensor liegt im Branch [`erweitert`](../../tree/erweitert).

## Was du bekommst

Für jeden Raum, den du angibst (Beispiel Raum 327):

| Sensor | Bedeutung |
|---|---|
| `sensor.raum_327_nachster_beginn` | Wann beginnt der nächste Unterricht im Raum? |
| `sensor.raum_327_ende` | Wann endet der laufende (oder nächste) Unterricht? |

Stunden mit kurzer Pause dazwischen (Standard: bis 20 Minuten) zählen als
ein Block. So wird nicht in jeder Pause abgesenkt. Entfallene Stunden werden
ignoriert.

## So funktioniert der Code

Es gibt nur zwei wichtige Dateien in `custom_components/webuntis_stundenplan/`:

| Datei | Aufgabe |
|---|---|
| `webuntis.py` | Holt den Stundenplan von WebUntis und rechnet damit. Normales Python ohne Home Assistant. |
| `sensor.py` | Baut daraus die Sensoren für Home Assistant. |
| `__init__.py` | Bleibt leer, muss aber existieren. |
| `manifest.json` | Steckbrief der Integration (Name, Version). |

Ablauf:

```
WebUntis  --(alle 15 min)-->  webuntis.py: stunden_holen()
                                   |  Liste aller Stunden
                                   v
                              webuntis.py: bloecke_fuer_raum()
                                   |  Blöcke für Raum 327
                                   v
Home Assistant --(jede min)--> sensor.py: update()
                                   |  naechster_beginn() / naechstes_ende()
                                   v
                              Sensor-Wert (Uhrzeit) -> Automatisierung -> Thermostat
```

Jede Zeile im Code ist kommentiert.

## Installation

1. HACS → ⋮ → **Benutzerdefinierte Repositories** →
   `https://github.com/timomaron/ha-webuntis-integration`, Kategorie **Integration**.
   Danach herunterladen. (Alternativ den Ordner `custom_components/webuntis_stundenplan`
   von Hand nach `/config/custom_components/` kopieren.)
2. In die `secrets.yaml` das Passwort schreiben:
   ```yaml
   webuntis_passwort: "dein-passwort"
   ```
3. In die `configuration.yaml`:
   ```yaml
   sensor:
     - platform: webuntis_stundenplan
       server: nessa.webuntis.com      # aus der WebUntis-Login-Adresse
       schule: meine-schule            # steht in der Login-Adresse hinter school=
       benutzer: timo
       passwort: !secret webuntis_passwort
       raeume:
         - "327"
       max_pause: 20                   # optional, in Minuten
   ```
4. Home Assistant neu starten.

## Beispiel-Automatisierung: Raum 327 heizen

```yaml
alias: Raum 327 – Heizung nach Stundenplan
mode: queued
triggers:
  # 10 Minuten vor Unterrichtsbeginn
  - trigger: time
    at:
      entity_id: sensor.raum_327_nachster_beginn
      offset: "-00:10:00"
    id: heizen
  # Zum Unterrichtsende
  - trigger: time
    at: sensor.raum_327_ende
    id: absenken
actions:
  - action: climate.set_temperature
    target:
      entity_id: climate.trv_1_raum_327
    data:
      temperature: "{{ 22 if trigger.id == 'heizen' else 16 }}"
```

## Zugang im Terminal testen (ohne Home Assistant)

```bash
pip install requests
python custom_components/webuntis_stundenplan/webuntis.py nessa.webuntis.com meine-schule timo
```

Das Passwort wird verdeckt abgefragt, dann erscheinen deine Stunden der nächsten 7 Tage.

## Tests

```bash
pip install -r requirements_test.txt
pytest
```

Die Tests simulieren WebUntis. Es wird also kein echtes Konto gebraucht.

> Konten, die nur über Schul-SSO oder Zwei-Faktor-Anmeldung funktionieren,
> werden von der WebUntis-Schnittstelle nicht unterstützt.
