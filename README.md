# WebUntis Stundenplan für Home Assistant

Eigene Home-Assistant-Integration, die den **persönlichen WebUntis-Stundenplan** liest
und als Kalender und Sensoren bereitstellt. Sie liefert nur Daten. Was damit passiert,
zum Beispiel die Heizung steuern, regeln die Automatisierungen in Home Assistant.

Entstanden im Rahmen des MINT-Projektkurses *Zukunftsingenieur:innen* (Projekt:
automatische Heizungssteuerung eines Klassenraums).

## Was die Integration bereitstellt

| Entität | Typ | Bedeutung |
|---|---|---|
| Stundenplan | Kalender | Alle Stunden mit Fach und Raum (`location`). Entfall standardmäßig ausgeblendet. |
| Nächste Stunde | Sensor (Zeitstempel) | Beginn der nächsten stattfindenden Stunde, Fach/Raum als Attribute. |
| Schultag heute | Binärsensor | An, wenn heute mindestens eine Stunde stattfindet. |
| Ferien | Binärsensor | An während der Ferien laut WebUntis. |
| Raum *X* belegt | Binärsensor (Belegung) | An, solange Unterricht im Raum ist. Kurze Pausen zählen mit. |
| Raum *X* nächster Beginn | Sensor (Zeitstempel) | Beginn des nächsten Unterrichtsblocks in diesem Raum. |
| Raum *X* Ende | Sensor (Zeitstempel) | Ende des laufenden (sonst des nächsten) Blocks in diesem Raum. |

Die Raum-Entitäten werden nur für die Räume angelegt, die du bei der Einrichtung
oder später in den Optionen auswählst.

**Blöcke:** Liegen zwischen zwei Stunden im selben Raum höchstens 20 Minuten
(einstellbar), gelten sie als ein Block. Der Raum wird in der Pause also nicht abgesenkt.
Entfallene Stunden zählen nie.

**Unterschiede zur HACS-Integration von JonasJoKuJonas**

- Fertige Zeitstempel-Sensoren pro Raum. Automatisierungen brauchen keinen
  Kalender-Trigger mehr, ein Zeit-Trigger mit Versatz reicht.
- Fällt WebUntis oder das Internet aus, wird bis zu 24 Stunden mit dem zuletzt
  geladenen Stundenplan weitergearbeitet, statt dass alle Entitäten „nicht verfügbar“ werden.
- Datensparsam: Abgerufen werden nur Zeiten, Fächer und Räume, keine Lehrkräfte
  und keine Klassen.
- Anmeldung pro Abruf und anschließende Abmeldung. Es bleibt keine Sitzung offen.

Beide Integrationen können parallel installiert sein, sie stören sich nicht.

## Installation über HACS

1. HACS → oben rechts ⋮ → **Benutzerdefinierte Repositories**.
2. URL dieses Repositories eintragen, Kategorie **Integration**, hinzufügen.
3. „WebUntis Stundenplan“ in HACS herunterladen und Home Assistant neu starten.
4. **Einstellungen → Geräte & Dienste → Integration hinzufügen → WebUntis Stundenplan**.
5. Als Server am einfachsten die komplette Adresse der WebUntis-Anmeldeseite einfügen,
   zum Beispiel `https://nessa.webuntis.com/WebUntis/?school=meine-schule#/basic/login`.
   Server und Schulname werden dann automatisch erkannt.
6. Benutzername und Passwort eingeben, danach die Räume auswählen.

Optionen (über **Konfigurieren** bei der Integration): Räume, Pausen zusammenfassen bis
(Minuten), Tage im Voraus (Standard 7), Abrufintervall (Standard 15 Minuten),
Entfall im Kalender anzeigen.

> **Hinweis:** Konten, die nur über Schul-SSO oder mit Zwei-Faktor-Anmeldung
> funktionieren, werden von der WebUntis-Schnittstelle nicht unterstützt.

## Beispiel: Heizung für Raum 327

Die Entitäts-IDs findest du unter *Einstellungen → Geräte & Dienste → WebUntis
Stundenplan → Entitäten*. Hier als Platzhalter `…_raum_327_…`.

```yaml
alias: Raum 327 – Heizung nach Stundenplan
mode: queued
triggers:
  - trigger: time
    at:
      entity_id: sensor.webuntis_timo_raum_327_nachster_beginn
      offset: "-00:10:00"
    id: heizen
  - trigger: time
    at: sensor.webuntis_timo_raum_327_ende
    id: absenken
actions:
  - choose:
      - conditions:
          - condition: trigger
            id: heizen
        sequence:
          - action: climate.set_temperature
            target:
              entity_id: climate.trv_1_raum_327
            data:
              temperature: 22
      - conditions:
          - condition: trigger
            id: absenken
        sequence:
          - action: climate.set_temperature
            target:
              entity_id: climate.trv_1_raum_327
            data:
              temperature: 16
```

Alternativ mit dem Belegungssensor (ohne Vorlauf):

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.webuntis_timo_raum_327_belegt
actions:
  - action: climate.set_temperature
    target:
      entity_id: climate.trv_1_raum_327
    data:
      temperature: "{{ 22 if trigger.to_state.state == 'on' else 16 }}"
```

## Zugang vorher testen (ohne Home Assistant)

```bash
pip install aiohttp
python scripts/probe.py "https://nessa.webuntis.com/WebUntis/?school=meine-schule" benutzername
```

Das Passwort wird verdeckt abgefragt. Ausgegeben werden die Stunden der nächsten
7 Tage, die gefundenen Räume und die nächsten Ferien.

## Aufbau

```
custom_components/webuntis_stundenplan/
├── api.py           JSON-RPC-Client für WebUntis (ohne Home-Assistant-Abhängigkeit)
├── timetable.py     Stunden, Blöcke pro Raum, Ferien (reine Logik)
├── coordinator.py   Abruf alle 15 min, Weiterarbeit mit altem Stand bei Ausfall
├── calendar.py      Kalender-Entität
├── sensor.py        Zeitstempel-Sensoren
├── binary_sensor.py Raum belegt, Schultag, Ferien
└── config_flow.py   Einrichtung und Optionen in der Oberfläche
```

Datenfluss: WebUntis (Internet) → `api.py` → `timetable.py` → Entitäten →
Automatisierung → MQTT/Zigbee2MQTT → Thermostat.

## Entwicklung

```bash
pip install -r requirements_test.txt
pytest
```

Die Tests simulieren WebUntis und prüfen Logik, Einrichtung, Optionen,
Zeitverhalten der Sensoren und das Verhalten bei Verbindungsabbruch.
