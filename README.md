# WebUntis timetable for Home Assistant

Shows **your own WebUntis timetable** as a **calendar** in Home Assistant.
You can then use the calendar in automations, for example to heat a
classroom only when there is a lesson in it.

The integration only provides the calendar. What you do with it is up to
your automations.

**Contents:** [Features](#features) · [Requirements](#requirements) ·
[Installation](#installation) · [Setup](#setup) ·
[Using the calendar](#using-the-calendar) ·
[Example: heating a room](#example-heating-a-room) ·
[How it works](#how-it-works) · [Limitations](#limitations)

---

## Features

- One calendar, `calendar.webuntis_stundenplan`, with every lesson of
  today and the next 7 days
- Cancelled lessons are left out
- Updates every 15 minutes
- Keeps the last known lessons if WebUntis or the internet is unreachable
- Setup in the Home Assistant UI: just search for your school, no server
  address needed
- Fetches only what is needed: times, subject and room (no teachers)

## Requirements

- Home Assistant
- A personal WebUntis account of a student or teacher (the username and
  password you use on the WebUntis website)
- The correct time zone in Home Assistant (**Settings → System → General**).
  Lesson times are read in this time zone.

## Installation

### Option A: HACS / Marketplace (recommended)

Since Home Assistant 2026.11, HACS is part of the built-in **Marketplace**.

1. Open HACS or the Marketplace and add this repository as a
   **custom repository** of type **Integration**:
   `https://github.com/timomaron/ha-webuntis-integration`
2. Download **WebUntis Stundenplan**.
3. **Restart** Home Assistant.

### Option B: Manually

In the Home Assistant terminal:

```bash
cd /tmp
wget -O webuntis.tar.gz https://github.com/timomaron/ha-webuntis-integration/archive/refs/heads/main.tar.gz
tar xzf webuntis.tar.gz
rm -rf /config/custom_components/webuntis_stundenplan
cp -r ha-webuntis-integration-main/custom_components/webuntis_stundenplan /config/custom_components/
```

Then **restart** Home Assistant.

To **update**, repeat the steps of your option.

## Setup

1. Go to **Settings → Devices & services → Add integration** and choose
   **WebUntis Stundenplan**.
2. **Find your school:** enter its name or town.
3. **Sign in:** pick your school from the list and enter your WebUntis
   username and password.

A test request checks your details right away. If something is wrong, you
see the error in the dialog.

You don't need to know your school's server. WebUntis's public school
search (the same one the Untis app uses) finds it for you.

## Using the calendar

Every lesson is one event in `calendar.webuntis_stundenplan`:

| Field | Content | Example |
|---|---|---|
| Title (`summary`) | Subject | `Physik` |
| Location (`location`) | Room (the first one if a lesson has several) | `327` |
| Start / end | Time of the lesson | `07:55` – `08:40` |

The calendar's **state** is `on` during a lesson and `off` otherwise.

In automations, use the action `calendar.get_events` to get the lessons of
a period, e.g. the next 15 minutes. Lessons already in progress are
included.

## Example: heating a room

This automation checks **every minute** whether there is a lesson in a
room within the next 15 minutes. If so, the thermostat is set to the
comfort temperature, otherwise to the eco temperature.

Because it looks 15 minutes ahead, you get two things for free:

- **Pre-heating:** heating starts 15 minutes before the lesson.
- **Short breaks:** if the next lesson starts within 15 minutes, the
  temperature is not lowered in between.

**Change the four values under `variables`** to match your room and
thermostat. Then add the automation in **Settings → Automations → Create
automation → ⋮ → Edit in YAML**.

```yaml
alias: Room heating by timetable
mode: single
variables:
  room: "327"                          # room name as shown in WebUntis
  thermostat: climate.trv_1_raum_327   # your thermostat
  comfort: 20                          # °C during lessons
  eco: 14                              # °C otherwise
triggers:
  - trigger: time_pattern
    minutes: /1
actions:
  # 1. Get all lessons in the next 15 minutes
  - action: calendar.get_events
    target:
      entity_id: calendar.webuntis_stundenplan
    data:
      duration:
        minutes: 15
    response_variable: agenda

  # 2. Is one of them in our room? Then comfort, otherwise eco.
  #    The pattern matches the room name exactly, so "327" does not
  #    also match "3270".
  - variables:
      lessons: "{{ agenda['calendar.webuntis_stundenplan'].events }}"
      in_room: "{{ lessons | selectattr('location', 'search', '^' ~ room ~ '([^0-9]|$)') | list }}"
      target_temp: "{{ comfort if in_room else eco }}"

  # 3. Only continue if something changes (saves the thermostat's battery)
  - condition: template
    value_template: >
      {{ state_attr(thermostat, 'temperature') | float(0) != target_temp | float
         or not is_state(thermostat, 'heat') }}

  # 4. Set the thermostat
  - action: climate.set_temperature
    target:
      entity_id: "{{ thermostat }}"
    data:
      temperature: "{{ target_temp }}"
      hvac_mode: heat
```

**More rooms:** copy the automation and change the values.

## How it works

```
 WebUntis           webuntis.py           calendar.py            Automation
    |                    |                     |                      |
    | <-- every 15 min - | <--- update() ----- |                      |
    | --- timetable ---> | --- lessons ------> |                      |
    |                    |                     | <-- every minute --- |
    |                    |                     | --- next 15 min ---> |
    |                    |                     |               lesson in room?
    |                    |                     |               comfort : eco
```

The files are in `custom_components/webuntis_stundenplan/`:

| File | Purpose |
|---|---|
| `webuntis.py` | Talks to WebUntis: finds the school, signs in, fetches the timetable, signs out. Plain Python, independent of Home Assistant |
| `calendar.py` | Turns the lessons into calendar events in Home Assistant |
| `config_flow.py` | The setup dialog |
| `__init__.py` | Starts and stops the integration |
| `translations/` | Texts of the setup dialog in English (`en.json`) and German (`de.json`) |
| `manifest.json` | Name and version of the integration |

### `webuntis.py`

WebUntis is used by sending a small JSON message to a web address. The
message says what WebUntis should do (`method`) and with which details
(`params`). WebUntis answers with `result`, or with `error`.

| Function | What it does |
|---|---|
| `anfrage()` | Sends one message to WebUntis and returns the result. All other functions use it |
| `schulen_suchen()` | Finds a school's server and internal name by its name or town |
| `stunden_holen()` | Signs in, fetches the timetable, signs out, and returns a simple list of lessons. Cancelled lessons are skipped |
| `zeitpunkt()` | Turns WebUntis numbers like `20261214` and `755` into a real time (14 Dec 2026, 07:55). `calendar.py` adds Home Assistant's time zone |

### `calendar.py`

The calendar stores the lessons and fills in three parts:

| Part | When it runs | What it does |
|---|---|---|
| `update()` | At start and every 15 minutes | Fetches today and the next 7 days from WebUntis. If that fails, the old lessons are kept |
| `event` | When Home Assistant needs the state | Returns the current or next lesson (`on` / `off`) |
| `async_get_events()` | When `calendar.get_events` is called | Returns the lessons in the requested period |

Only `update()` talks to WebUntis. The other two only read the stored
lessons, so they are fast.

**Why 7 days?** It costs the same single request as one day. If WebUntis is
unreachable for a while, the calendar still knows the coming lessons.

The code is commented line by line in German.

## Limitations

- Accounts that can only sign in via school SSO or two-factor
  authentication are not supported by the WebUntis interface.
- Parent accounts don't work, because they have no timetable of their own.
- If a lesson has several rooms, only the first one is used.
- Changes in WebUntis appear in Home Assistant after up to 15 minutes.

---

Created in the STEM project course *Zukunftsingenieur:innen* (project:
automatic heating control for a classroom). Earlier versions are kept in
the branches [`yaml`](../../tree/yaml), [`sensoren`](../../tree/sensoren)
and [`erweitert`](../../tree/erweitert).
