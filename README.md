# WebUntis timetable for Home Assistant

A **simple** Home Assistant integration. It reads your own WebUntis timetable
and provides it in Home Assistant **as a calendar**. That is all it does.
What happens with the calendar, for example controlling the heating of a
room, is up to your automations.

Created in the STEM project course *Zukunftsingenieur:innen*
(project: automatic heating control for a classroom).

> Older versions: branch [`yaml`](../../tree/yaml) (setup via configuration.yaml),
> [`sensoren`](../../tree/sensoren) (timestamp sensors per room) and
> [`erweitert`](../../tree/erweitert) (options menu, holiday sensor, etc.).

## What you get

A calendar `calendar.webuntis_stundenplan`. Every lesson is an event:

| Field | Content | Example |
|---|---|---|
| Title (`summary`) | Subject | `Physik` |
| Location (`location`) | Room | `327` |
| Start / end | Time of the lesson | `07:55` – `08:40` |

Cancelled lessons are left out entirely. The integration loads today and the
next 7 days and checks for changes every 15 minutes. If WebUntis or the
internet is unreachable, the previous events are kept.

## How the code works

The files in `custom_components/webuntis_stundenplan/`:

| File | Purpose |
|---|---|
| `config_flow.py` | Setup dialog in the UI: search school, sign in, check with a test request |
| `__init__.py` | Starts and stops the integration |
| `calendar.py` | Provides the lessons to Home Assistant as a calendar |
| `webuntis.py` | Searches the school and fetches the timetable from WebUntis (plain Python, no Home Assistant) |
| `translations/` | Texts of the setup dialog (German and English) |
| `manifest.json` | Basic information about the integration (name, version) |

```
WebUntis --(every 15 min)--> webuntis.py: stunden_holen()
                                  |  list of lessons
                                  v
                             calendar.py: update()  -> events (CalendarEvent)
                                  |
                                  v
Automation --(every min)--> calendar.get_events -> room 327? -> thermostat
```

Every line of the code is commented (in German).

## Installation

1. **Download:** In HACS or the Marketplace (since Home Assistant 2026.11),
   add `https://github.com/timomaron/ha-webuntis-integration` as a custom
   repository of type **Integration** and download **WebUntis Stundenplan**.

   Alternatively, without HACS, in the terminal:
   ```bash
   cd /tmp
   wget -O webuntis.tar.gz https://github.com/timomaron/ha-webuntis-integration/archive/refs/heads/main.tar.gz
   tar xzf webuntis.tar.gz
   rm -rf /config/custom_components/webuntis_stundenplan
   cp -r ha-webuntis-integration-main/custom_components/webuntis_stundenplan /config/custom_components/
   ```
2. **Restart** Home Assistant.
3. **Settings → Devices & services → Add integration → WebUntis Stundenplan**.
4. **Find your school:** type its name or town, e.g. `Waltrop`.
5. **Sign in:** pick your school from the list and enter your WebUntis
   **username** and **password** (the same as on the WebUntis website).

You don't need to know the server or the school's internal login name.
WebUntis's public school search (the one the Untis app uses) provides both.
When you submit, a test request is made right away. If something is wrong,
the error is shown directly in the dialog (e.g. "Username or password is wrong").

> **Switching from the YAML version:** First delete the `calendar:` block with
> `platform: webuntis_stundenplan` from `configuration.yaml` and the
> `webuntis_passwort` line from `secrets.yaml`.

## Automation: heating room 327

Every minute, the automation checks whether there is a lesson in room 327
within the next 15 minutes (lessons already in progress included). This
gives you two things automatically:

- **Pre-heating:** heating starts 15 minutes before a lesson begins.
- **Bridging breaks:** for breaks shorter than 15 minutes the next lesson is
  already in view, so the temperature is not lowered.

```yaml
alias: Room 327 heating control
mode: single
triggers:
  - trigger: time_pattern
    minutes: /1
actions:
  # 1. Get all events in the next 15 minutes (lessons in progress included)
  - action: calendar.get_events
    target:
      entity_id: calendar.webuntis_stundenplan
    data:
      duration:
        minutes: 15
    response_variable: agenda

  # 2. Target temperature: lesson in 327 -> 20 °C, otherwise 14 °C
  #    '^327([^0-9]|$)' = location starts with 327, followed by a non-digit
  #    or the end of the text (so 3270 does not match). Also works for "327, 328".
  - variables:
      events: "{{ agenda['calendar.webuntis_stundenplan'].events }}"
      events_327: "{{ events | selectattr('location', 'search', '^327([^0-9]|$)') | list }}"
      target_temp: "{{ 20 if events_327 else 14 }}"

  # 3. Only continue if something would change (saves the thermostat's battery)
  - condition: template
    value_template: >
      {{ state_attr('climate.trv_1_raum_327', 'temperature') | float(0) != target_temp | float
         or not is_state('climate.trv_1_raum_327', 'heat') }}

  # 4. Set the thermostat
  - action: climate.set_temperature
    target:
      entity_id: climate.trv_1_raum_327
    data:
      temperature: "{{ target_temp }}"
      hvac_mode: heat
```

More rooms: copy the automation and replace `327` and the thermostat.

## Testing your login in the terminal (without Home Assistant)

In the root folder of the repository:

```bash
pip install requests
# 1. Find your school -> shows server and login name
python -m custom_components.webuntis_stundenplan.webuntis suche Waltrop
# 2. Show your timetable with these details
python -m custom_components.webuntis_stundenplan.webuntis SERVER SCHOOL USERNAME
```

The password is asked for without being shown, then your lessons for the next
7 days are printed.

## Tests

```bash
pip install -r requirements_test.txt
pytest
```

The tests simulate WebUntis, so no real account is needed.

> Accounts that can only sign in via school SSO or two-factor authentication
> are not supported by the WebUntis interface.
