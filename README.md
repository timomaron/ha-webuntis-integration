# WebUntis Stundenplan für Home Assistant

Eine **einfache** Home-Assistant-Integration. Sie liest den eigenen
WebUntis-Stundenplan und stellt ihn in Home Assistant **als Kalender** bereit.
Mehr macht sie nicht. Was mit dem Kalender passiert, zum Beispiel die Heizung
eines Raums steuern, regelst du in einer Automatisierung.

Entstanden im MINT-Projektkurs *Zukunftsingenieur:innen*
(Projekt: automatische Heizungssteuerung eines Klassenraums).

> Ältere Versionen: Branch [`sensoren`](../../tree/sensoren) (Zeitstempel-Sensoren pro Raum)
> und Branch [`erweitert`](../../tree/erweitert) (Einrichtungsmenü, Ferien-Sensor usw.).

## Was du bekommst

Einen Kalender `calendar.webuntis_stundenplan`. Jede Unterrichtsstunde ist ein Termin:

| Feld | Inhalt | Beispiel |
|---|---|---|
| Titel (`summary`) | Fach | `Physik` |
| Ort (`location`) | Raum | `327` |
| Beginn / Ende | Uhrzeit der Stunde | `07:55` – `08:40` |

Entfallene Stunden kommen gar nicht erst in den Kalender. Geladen werden
heute und die nächsten 7 Tage, neu abgefragt wird alle 15 Minuten. Ist
WebUntis oder das Internet nicht erreichbar, bleiben die alten Termine stehen.

## So funktioniert der Code

Es gibt nur zwei wichtige Dateien in `custom_components/webuntis_stundenplan/`:

| Datei | Aufgabe |
|---|---|
| `webuntis.py` | Holt den Stundenplan von WebUntis (normales Python, ohne Home Assistant) |
| `calendar.py` | Gibt die Stunden als Kalender an Home Assistant |
| `__init__.py` | Bleibt leer, muss aber existieren |
| `manifest.json` | Steckbrief der Integration (Name, Version) |

```
WebUntis --(alle 15 min)--> webuntis.py: stunden_holen()
                                 |  Liste der Stunden
                                 v
                            calendar.py: update()  -> Termine (CalendarEvent)
                                 |
                                 v
Automatisierung --(jede min)--> calendar.get_events -> Raum 327? -> Thermostat
```

Jede Zeile im Code ist kommentiert.

## Installation

1. HACS → ⋮ → **Benutzerdefinierte Repositories** →
   `https://github.com/timomaron/ha-webuntis-integration`, Kategorie **Integration**.
   Danach herunterladen. Alternativ den Ordner `custom_components/webuntis_stundenplan`
   von Hand nach `/config/custom_components/` kopieren.
2. Das Passwort in die `secrets.yaml` schreiben:
   ```yaml
   webuntis_passwort: "dein-passwort"
   ```
3. In die `configuration.yaml` eintragen:
   ```yaml
   calendar:
     - platform: webuntis_stundenplan
       server: nessa.webuntis.com      # aus der WebUntis-Login-Adresse
       schule: meine-schule            # steht in der Login-Adresse hinter school=
       benutzer: timo
       passwort: !secret webuntis_passwort
       # name: WebUntis Stundenplan    # optional, bestimmt die Entitäts-ID
   ```
4. Home Assistant neu starten.

## Automatisierung: Raum 327 heizen

Jede Minute wird nachgesehen, ob in den nächsten 15 Minuten (laufende Stunden
eingeschlossen) Unterricht in Raum 327 ist. Dadurch passieren zwei Dinge von selbst:

- **Vorheizen:** 15 Minuten vor Stundenbeginn wird schon geheizt.
- **Pausen überbrücken:** Bei Pausen unter 15 Minuten ist die nächste Stunde schon
  im Blick, also wird nicht abgesenkt.

```yaml
alias: Raum 327 Heizungskontrolle
mode: single
triggers:
  - trigger: time_pattern
    minutes: /1
actions:
  # 1. Alle Termine der nächsten 15 Minuten holen (laufende Stunden inklusive)
  - action: calendar.get_events
    target:
      entity_id: calendar.webuntis_stundenplan
    data:
      duration:
        minutes: 15
    response_variable: agenda

  # 2. Ziel-Temperatur: Unterricht in 327 -> 20 °C, sonst 14 °C
  #    '^327([^0-9]|$)' = Ort beginnt mit 327, danach kommt keine Ziffer
  #    oder der Text ist zu Ende (also nicht 3270). Klappt auch bei "327, 328".
  - variables:
      termine: "{{ agenda['calendar.webuntis_stundenplan'].events }}"
      termine_327: "{{ termine | selectattr('location', 'search', '^327([^0-9]|$)') | list }}"
      ziel: "{{ 20 if termine_327 else 14 }}"

  # 3. Nur weitermachen, wenn sich etwas ändern würde (schont die Batterie)
  - condition: template
    value_template: >
      {{ state_attr('climate.trv_1_raum_327', 'temperature') | float(0) != ziel | float
         or not is_state('climate.trv_1_raum_327', 'heat') }}

  # 4. Thermostat stellen
  - action: climate.set_temperature
    target:
      entity_id: climate.trv_1_raum_327
    data:
      temperature: "{{ ziel }}"
      hvac_mode: heat
```

Weitere Räume: Automatisierung kopieren und `327` sowie das Thermostat ersetzen.

## Zugang im Terminal testen (ohne Home Assistant)

Im Hauptordner des Repositorys:

```bash
pip install requests
python -m custom_components.webuntis_stundenplan.webuntis nessa.webuntis.com meine-schule timo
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
