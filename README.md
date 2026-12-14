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
| Location (`location`) | Room (the first one if there are several) | `327` |
| Start / end | Time of the lesson | `07:55` – `08:40` |

Cancelled lessons are left out entirely. The integration loads today and the
next 7 days and checks for changes every 15 minutes. If WebUntis or the
internet is unreachable, the previous events are kept.

## How the code works

### Overview

The integration has one job: **fetch the timetable and hand it to Home
Assistant as a calendar.** All heating logic lives in a Home Assistant
automation, not in the integration.

```
 WebUntis                webuntis.py              calendar.py             Automation
(school server)        (fetches data)         (provides calendar)       (controls heating)
     |                       |                        |                        |
     |  <- every 15 min ---  |  <-- update() -------- |                        |
     |  -- timetable ----->  |  --- list of --------> |                        |
     |                       |      lessons           |  <- every minute ----- |
     |                       |                        |  --- next 15 min ----> |
     |                       |                        |                 room 327? 20 °C : 14 °C
```

### The files

All files are in `custom_components/webuntis_stundenplan/`:

| File | Purpose |
|---|---|
| `webuntis.py` | Talks to WebUntis: finds the school and fetches the timetable. Plain Python, nothing to do with Home Assistant |
| `calendar.py` | Turns the lessons into calendar events in Home Assistant |
| `config_flow.py` | Setup dialog in the UI: search school, sign in, test request |
| `__init__.py` | Starts and stops the integration |
| `translations/en.json` | Texts of the setup dialog |
| `manifest.json` | Basic information: name, version |

### `webuntis.py`: talking to WebUntis

WebUntis is used like this: you send a small JSON message to a web address.
It says what WebUntis should do (`method`) and with which details (`params`).
WebUntis answers with `result`, or with `error` if something went wrong.

| Function | What it does |
|---|---|
| `anfrage()` | Sends **one** message to WebUntis and returns the result. Raises an error if WebUntis reports one. All other functions use it |
| `schulen_suchen()` | Uses WebUntis's public school search: from a name like `Waltrop` it gets the school's **server** and **internal login name**, which are needed to sign in |
| `stunden_holen()` | The main function, in four steps (below) |
| `zeitpunkt()` | Turns WebUntis numbers like `20261214` and `755` into a real time: 14 Dec 2026, 07:55 |

`stunden_holen()` step by step:

1. **Sign in** (`authenticate`) with username and password. WebUntis returns a
   session number, which is sent along with every further request, and your
   person number.
2. **Fetch the timetable** (`getTimetable`) for your person number and the
   requested days. Only room and subject names are requested, no teachers
   (data minimisation).
3. **Sign out** (`logout`).
4. **Simplify** the answer: skip cancelled lessons, take the subject and the
   room, convert the times and sort by start time.

Result: a list like
`[{"beginn": 07:55, "ende": 08:40, "fach": "Physik", "raum": "327"}, ...]`

### `calendar.py`: the calendar in Home Assistant

The class `StundenplanKalender` is based on Home Assistant's `CalendarEntity`,
so the calendar view, the on/off state and the action `calendar.get_events`
work automatically. It stores the events in `self.termine` and fills in three
parts:

| Part | When it runs | What it does |
|---|---|---|
| `update()` | At start and every 15 minutes | Calls `stunden_holen()` for today and the next 7 days and turns each lesson into an event. **If it fails, the old events are kept**, so the heating keeps working |
| `event` | Whenever Home Assistant needs the state | Returns the current or next lesson. State `on` during a lesson, otherwise `off` |
| `async_get_events()` | When the automation calls `calendar.get_events` | Returns all events that overlap with the requested period, including lessons already in progress |

Only `update()` talks to WebUntis. The other two only read the stored events,
so they are fast.

### Why 7 days and every 15 minutes?

- **15 minutes:** timetable changes reach Home Assistant quickly enough
  without asking WebUntis too often.
- **7 days:** it costs the same single request as one day, and if WebUntis is
  unreachable for a while, the calendar still has the coming lessons.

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

> Accounts that can only sign in via school SSO or two-factor authentication
> are not supported by the WebUntis interface.
