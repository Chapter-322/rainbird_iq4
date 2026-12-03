# Rain Bird IQ4 Integration for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/integration)

A Home Assistant custom integration for **Rain Bird IQ4** cloud-connected irrigation controllers (ESP-TM2, ESP-ME3 and compatible models).

> **Note:** This integration uses the unofficial Rain Bird IQ4 cloud API. It is not affiliated with or endorsed by Rain Bird Corporation. The API may change without notice.

---

## Requirements

- Home Assistant 2025.1 or newer
- Rain Bird IQ4 account (https://iq4.rainbird.com)
- A Rain Bird controller connected to the IQ4 cloud (e.g. ESP-TM2, ESP-ME3)
- Controller must be fully set up on the IQ4 web portal (https://iq4.rainbird.com) before installing this integration

---

## Features

- **Real-time station monitoring** — zone status (idle / running / paused), last run time, last completed run, active/inactive flag
- **Program monitoring** — schedule status for Weekly, Odd, Even and Cyclic programs, with next run date for all types
- **Rain delay sensor** — days remaining
- **Local sensor state** — state of the controller's SEN terminals
- **Forecast rain delay** — enabled/disabled with threshold attributes
- **Controller status** — connected to cloud, operating mode, alarms and warnings
- **Multi-controller support** — accounts with multiple controllers can add each one as a separate integration entry
- **7 actions** to control irrigation, rain delay, and seasonal adjust settings
- **Calendar** — upcoming irrigation events per program (all schedule types supported)
- **One device per zone** — each zone has its own device, linked to the controller, with an on/off switch, so zones can be placed in different areas
- **Controls on the device page** — rain delay slider and a Run button per program
- **Configurable polling intervals** — separate intervals for real-time, config, and program data
- **Manual refresh button** — force immediate update of all data, rate-limited to avoid excessive cloud requests
- **Optional Lovelace card** — compact zone controls with per-zone durations and optimistic feedback
- **Fault tolerance** — tolerates up to 3 consecutive API errors before marking entities unavailable
- **AWS WAF bypass** — all API calls use `curl_cffi` to impersonate a browser, ensuring compatibility across all controller types

---

## Installation

### Via HACS (recommended)

1. Open HACS in Home Assistant
2. Search for **Rain Bird IQ4** and install it
3. Restart Home Assistant

If the search finds nothing, your HACS does not list it yet: add it as a
custom repository first. In HACS, open the three dots menu → **Custom
repositories**, add `https://github.com/Chapter-322/rainbird_iq4` with type
**Integration**, then search again.

To use the bundled Lovelace card, add this dashboard resource after restarting:

```text
/rainbird_iq4/rainbird_iq4_card.js
```

Resource type: **JavaScript module**. Add it without a version: from v1.4.2 the
integration appends `?v=<version>` to that resource on every start, so browsers
and the Companion app pick up card updates on their own. In Lovelace YAML mode
the resource is read-only for the integration, so bump the version by hand (or
reload the browser cache) after updating.

### Manual

1. Download the latest release
2. Copy the `custom_components/rainbird_iq4` folder to your HA `config/custom_components/` directory
3. Restart Home Assistant

For the bundled Lovelace card, add this dashboard resource:

```text
/rainbird_iq4/rainbird_iq4_card.js
```

Resource type: **JavaScript module**. Add it without a version: from v1.4.2 the
integration appends `?v=<version>` to that resource on every start, so browsers
and the Companion app pick up card updates on their own. In Lovelace YAML mode
the resource is read-only for the integration, so bump the version by hand (or
reload the browser cache) after updating.

---

## Configuration

1. Go to **Settings → Devices & Services → Add Integration**
2. Search for **Rain Bird IQ4**
3. Enter your Rain Bird IQ4 username and password
4. If you have multiple controllers, select the one to configure

Repeat the process to add additional controllers.

### Options

After setup, click **Configure** on the integration to adjust the authentication channel and polling intervals:

| Setting | Default | Range | Description |
|---|---|---|---|
| Authentication channel | Web portal | Web portal / Mobile app | How the integration logs in. Use *Mobile app* if zone control fails with a 403 (see Known Limitations). Changing this reloads the integration. |
| Real-time interval | 30s | 10–300s | Station status, alarms |
| Config interval | 5 min | 60–3600s | Rain delay, forecast, controller mode |
| Program interval | 1 hour | 5 min–24h | Programs, schedules, seasonal adjust |
| Zone switch run time | 10 min | 1–100 min | How long a zone runs when its switch is turned on |

---

## Entities

### Devices

Since v1.8.0 the controller and each of its zones are separate devices. A zone
device (named after the zone, e.g. `Station 001 - Allee`) is linked to the
controller and holds the zone's status sensor and its switch, so each zone can
be assigned to its own area. Everything else stays on the controller device.

### Sensors
| Entity | Description |
|---|---|
| Station 001–N | Zone status: `idle` / `running` / `paused` |
| Program A–N Status | Program status: `scheduled` / `not_scheduled` / `disabled` / `controller_off` |
| Rain Delay | Days remaining (0 = no delay) |
| Controller Mode | `auto` / `off` (attributes: `raw_mode`, `mode_source`: `satellite` / `fallback`) |
| Alarms | Unacknowledged alarm count |
| Warnings | Unacknowledged warning count |

**Controller Mode attributes:** raw_mode — the mode exactly as Rain Bird reports it. Only *auto* and *off* are mapped so far; if Controller Mode shows *Unknown*, please report this value in an issue. mode_source — where the mode came from: *satellite* (GetSatellite) or *fallback* (GetSatelliteList, used when GetSatellite is refused). Only a *satellite* OFF suspends program schedules (see Program status).

**Station attributes:** terminal, last_run, last_run_completed, remaining time, run_ends_at, is_active

`run_ends_at` is the timestamp at which the current run is due to finish, taken
from the controller itself, and carries a value only while a zone is
irrigating. The attribute is only published by controllers that report state
over Rain Bird's MQTT channel (ESP-TM2 and similar); on the rest it is absent
altogether and zone state keeps coming from the REST status and `remaining`
alone. The card shows the requested duration until the controller's own end
time arrives, then counts down in minutes and seconds from it; where the
attribute is absent it keeps estimating from the requested duration instead.

**Program attributes (Weekly):** start_time, schedule_type, week_days, steps, weather_adjust, seasonal_adjust, next_run

**Program attributes (Odd/Even):** start_time, schedule_type, excluded_days, steps, weather_adjust, seasonal_adjust, next_run

**Program attributes (Cyclic):** start_time, schedule_type, skip_days, excluded_days, steps, weather_adjust, seasonal_adjust, next_run

weather_adjust is *automatic* (Automatic Seasonal Adjust in the Rain Bird
app), *manual* (Manual Seasonal Adjust, at the seasonal_adjust percentage) or
*unknown*. All programs also carry raw_program_type and raw_et_adjust_type,
the values as Rain Bird reports them; schedule_type reads *weekly* and
weather_adjust *unknown* for anything not yet mapped.

**Program status:** *disabled* if the program is turned off, *not_scheduled*
if it has no start time or (weekly) no days, *controller_off* if it has a
schedule but the controller is set to OFF, and *scheduled* otherwise, in that
order of precedence. In OFF Rain Bird suspends every schedule, as the app
shows with "Not scheduled": the program keeps its start_time, days and steps,
but has no next_run and its calendar shows no events. The Rain Bird app keeps
offering Manual Water and Run Now in OFF, so zone switches and Run Program
buttons stay available too. Only the OFF mode suspends the schedule; an
unmapped Controller Mode leaves it as it is. If GetSatellite is refused
(403), as on some ME3 accounts on the web channel, the controller mode comes
from a fallback (mode_source: *fallback* on the Controller Mode sensor) and
programs never show *controller_off* (see "ME3: Program Status / Calendar /
Controller Mode missing").

### Binary Sensors
| Entity | Description |
|---|---|
| Connected | Controller connected to IQ4 cloud |
| Forecast Rain Delay | Forecast-based rain delay enabled (*Enabled* / *Disabled*) |

**Forecast attributes (when enabled):** percent threshold, rainfall threshold (inches), delay_days

### Calendar
One calendar entity per scheduled program showing upcoming irrigation events. Supports Weekly, Odd, Even and Cyclic schedule types. While the controller is set to OFF the calendars are empty, so calendar triggers in automations do not fire.

### Switches
One per zone, on the zone's device. Turning it on runs the zone for the
**Zone switch run time** set in the integration options (10 minutes by
default); turning it off stops it. Use the `start_zone` action to pick a
different duration for a single run. A paused zone reads as off.

### Number
- **Rain Delay** — days of rain delay, 0–14 (0 clears it). Same as the `set_rain_delay` action; the Rain Delay sensor is still there.

### Buttons
- **Run Program A–N** — runs the program now with its own run times, same as the `start_program` action
- **Refresh** — triggers immediate update of all three coordinators

Refresh requests are rate-limited to one successful refresh every 30 seconds. This prevents repeated button presses or stale browser tabs from generating a burst of cloud API calls.

---

## Lovelace Card

The integration includes an optional dashboard card for quick irrigation control.

![Rain Bird IQ4 Lovelace card](docs/images/rainbird-iq4-card.png)

Add this card manually to a dashboard:

```yaml
type: custom:rainbird-iq4-card
title: Garden irrigation
auto: true
default_duration: 10
```

The card auto-discovers Rain Bird IQ4 station sensors, shows connection/rain-delay/alert status, and lets you set a separate duration for each zone before starting it.

Card options:

| Option | Default | Description |
|---|---|---|
| `title` | `Rain Bird IQ4` | Header shown on the card |
| `auto` | `true` | Auto-discover station entities |
| `default_duration` | `10` | Initial run duration in minutes |
| `entities` | unset | Fixed list of station entities |
| `show_programs` | `true` | Show program schedule/status rows |
| `hide_inactive_programs` | `false` | Hide programs that are not scheduled, disabled, or suspended by the controller being OFF |
| `hide_inactive_stations` | `false` | Hide stations not assigned to any program |
| `refresh_throttle_seconds` | `30` | Minimum seconds between refresh button calls from the card |
| `start_refresh_delay_seconds` | — | Ignored since v1.5.0 |
| `stop_refresh_delay_seconds` | — | Ignored since v1.5.0 |

Since v1.5.0 the integration schedules its own refreshes after a start or a
stop, repeating until the controller confirms the command,
and refreshes only the data that changes instead of everything the card's
refresh button pulls. The two delay options above no longer do anything;
leaving them in an existing card config is harmless.

### Entity names and languages

Since v1.6.0 entity names come from the integration's translation files rather
than being built in code, so Home Assistant shows them in its own language
where a translation exists. English, French and Spanish ship with the
integration; contributions for other languages are welcome — add
`translations/<code>.json` with the same keys as `translations/en.json`.

Entity names follow the language of the Home Assistant instance, set under
Settings > System > General, because Home Assistant resolves an entity's name
when it registers it. Entity states follow each user's own profile language. Displayed names read the same as before
(`<controller> Alarms`, `<controller> Program A Status`) because Home Assistant
composes them from the device name plus the entity name. Zone names still come
from the controller itself and are never translated.

Entity IDs are unchanged.

### Live updates

On controllers that report over Rain Bird's MQTT channel, the integration also
keeps a WebSocket open to the same real-time channel the IQ4 website uses, and
applies zone state, the local sensor and the controller's online state about a
second after the controller reports them, instead of waiting for the next poll.
Zones started from the Rain Bird app or the controller's own panel show up just
as quickly.

Polling continues regardless: alarms, programs, rain delay, zone names and the
event log have no real-time equivalent, and polling is also the safety net for
a connection that goes quiet. While live updates are flowing, the real-time
poll interval drops to 120 seconds on its own and returns to the configured
one when they stop.

Turn it off under the integration's options if a firewall blocks the
connection; everything then works as it did before v1.7.0.

---

## Actions

| Action | Description |
|---|---|
| `rainbird_iq4.start_zone` | Start a zone manually (1–100 min) |
| `rainbird_iq4.start_program` | Run a saved program manually (uses the program's own per-station run times) |
| `rainbird_iq4.stop_zone` | Stop a running zone |
| `rainbird_iq4.set_rain_delay` | Set rain delay in days (0 = clear) |
| `rainbird_iq4.enable_forecast_rain_delay` | Enable forecast-based rain delay |
| `rainbird_iq4.disable_forecast_rain_delay` | Disable forecast-based rain delay |
| `rainbird_iq4.set_weather_adjust_automatic` | Enable automatic seasonal adjust for a program |
| `rainbird_iq4.set_weather_adjust_manual` | Set manual seasonal adjust % for a program |

All zone and program actions use entity selectors filtered to Rain Bird IQ4 entities.

---

## Known Limitations

### US accounts: zone control returns 403

On **US-based accounts** without an active **IQ Access subscription**, Rain Bird's web/IQ channel caps account access (the controller shows as "0 Controller Tier" / greyed out on the IQ4 website). Since this integration logs in through that same web channel by default, manual zone control (`start_zone` / `stop_zone`) fails with `403` on `ManualOps/StartStations`. Read-only data (status, rain delay, alarms) still works.

**EU accounts are not affected** (confirmed in the Netherlands and Germany): full functionality works without any subscription.

**If you're in the US and hit this, you have two options:**

1. **Switch the authentication channel to "Mobile app" (no subscription needed).** Go to the integration's **Configure** screen and set **Authentication channel** to *Mobile app*. This logs in the same way the official Rain Bird 2.0 app does, which is not subject to the web-channel cap, so zone control works on the free tier. You can also pick this channel when first adding the integration.
2. **Activate Rain Bird's free 1-month IQ Access trial** from the IQ4 website (Admin → Subscriptions → IQ Access), which restores the web channel too.

This is a restriction on Rain Bird's account tiers, not a bug in this integration.

### ME3: Program Status / Calendar / Controller Mode missing

On some **ESP-ME3** accounts, Program Status sensors and Calendar entities don't get created, and Controller Mode shows "Off" despite an active schedule in the app. This happens when the web/IQ auth channel returns `403` or an unusable response on the endpoints these entities are built from — the same underlying account-tier restriction described above, just affecting a different set of endpoints.

If GetSatellite is refused (403), as on some ME3 accounts on the web channel, the controller mode comes from a fallback (mode_source: *fallback* on the Controller Mode sensor) and programs never show *controller_off*, because that fallback can read OFF while the schedule is running. The log also records it at INFO level (`GetSatellite unavailable for satellite …, using GetSatelliteList fallback`), which Home Assistant's default warning level hides.

**Fix:** switch **Authentication channel** to **Mobile app** in the integration's **Configure** screen (same fix as the US zone-control 403). Confirmed to resolve this on an affected account. If you already switched to the app channel to fix zone control, these entities should already be working.

### Manually-started zones: status is estimated, not confirmed

When you start a zone manually (`start_zone`, or the app's own "Quick Run"/"Custom Run"), Rain Bird's cloud does not expose any real-time confirmation that the zone is actually running — neither the live-status endpoint nor the real-time push channel reflect manual starts (only program-triggered runs, including `start_program`, are reported this way). The official app has the same limitation and works around it with a local countdown based on the duration you requested, rather than a confirmed hardware status.

This integration does the same: once a `start_zone` call is accepted by the backend, the station shows as "running" for the requested duration and then reverts to idle, regardless of what actually happens at the controller. If the physical run is interrupted early (e.g. a rain sensor override), the sensor may briefly show "running" after the fact. Program-triggered runs (including via `start_program`) don't have this limitation — their status is confirmed in near real time.

### Other limitations

- **Unofficial API** — Rain Bird does not provide a public API. This integration reverse-engineers the IQ4 web app traffic. It may break if Rain Bird changes their backend.
- **AWS WAF** — The Rain Bird cloud is protected by AWS WAF, which blocks standard HTTP clients. This integration uses `curl_cffi` to impersonate a browser. Excessive login attempts may trigger a temporary ban.
- **AWS WAF JavaScript challenge on some accounts** — a small number of accounts hit a more aggressive WAF level that returns an HTTP 202 JavaScript challenge instead of HTTP 200, which `curl_cffi` cannot solve (it requires a real JS engine). If login fails this way, try entering your **Rain Bird account name** instead of your email in the login field — this has resolved it for at least one affected account (the account name is the editable display name under Account Settings on the IQ4 website, e.g. "John Smith" — not the numeric Account ID shown in the mobile app). There is currently no code fix for accounts where this workaround doesn't help.
- **Cloud-dependent** — The integration requires an active internet connection and Rain Bird IQ4 cloud service. Local control is not supported.
- **Token-based auth** — Authentication tokens are cached on disk and refreshed automatically every ~2 hours. A restart may briefly show entities as unavailable while the token is refreshed. Since v1.0.7 the cache lives in `/config/.storage/rainbird_iq4_token_<account-hash>.json` (one file per account, survives HACS updates). The old file at `custom_components/rainbird_iq4/rainbird_iq4_token.json` is unused and can be deleted.
- **Timestamps in local time** — Rain Bird event log timestamps are in controller local time, not UTC.
- **Local sensor entity reflects the terminals, not a sensor model** — the "Local Sensor" binary sensor reports the electrical state of the controller's SEN terminals: open (Wet) or closed (Dry). Controllers shipped without a sensor carry a factory jumper across those terminals and will therefore read Dry permanently, which is correct — the controller sees no rain because nothing can signal it. The terminals also accept sensors other than rain sensors (freeze sensors, for example), which is why the entity is not named after rain. The sensor model reported by IQ4 has been observed to disagree with the hardware actually connected, so it is exposed as an attribute only and never drives the state. The entity only appears on controllers reporting `isMQTT`, since the REST API does not carry this state.

---

## Tested Hardware

| Model | Firmware | Status |
|---|---|---|
| Rain Bird ESP-TM2 (controller types 69, 70, 71) | 2.29.0 | ✅ Full support |
| Rain Bird ESP-ME3 | 3.11.0 | ✅ Full support (requires complete IQ4 web setup) |

Please open an issue if you have a different model and want to help test.

---

## Troubleshooting

**"Reauthentication required" / entities unavailable after a password change:** when Rain Bird refuses the stored password, the integration stops logging in altogether (repeated refused logins can get the account locked or the IP blocked by Rain Bird's bot protection) and Home Assistant shows a reauthentication prompt under Settings → Devices & Services. Enter the current password there and the integration resumes. If the password is right but still refused, sign in on the IQ4 website: the account may need a password change or new terms accepted. Other login failures, such as network errors or a WAF challenge, are retried after a pause of 1, 5 and then 15 minutes instead of on every poll.

**Controller shows as "Demo" or entities show weird data:** make sure the controller is fully set up on the IQ4 **website** (not just the mobile app). Remove any leftover Demo controller from your IQ4 account, verify your real controller appears at https://iq4.rainbird.com, and go through its configuration pages once, saving the settings. Then reload the integration.

If the integration fails to load or entities are missing, you can run the diagnostic script to check which API endpoints are available for your controller:

```bash
curl -O https://raw.githubusercontent.com/Chapter-322/rainbird_iq4/main/tools/diagnose.sh
chmod +x diagnose.sh
./diagnose.sh your@email.com yourpassword
```

Share the generated `diagnostic_*.json` file in a GitHub issue.

---

## Contributing

Contributions are welcome. Please open an issue before submitting a pull request to discuss the proposed change.

If Rain Bird changes their API and the integration breaks, issues with debug logs are especially helpful.

---

## License

MIT

---

## Credits

- [@andreypopov](https://github.com/andreypopov) — Lovelace card and refresh rate limiting
- [@allenporter](https://github.com/allenporter) — IQ4 protocol specification and pyrainbird collaboration
- Inspired by the work discussed in [HA Core issue #142123](https://github.com/home-assistant/core/issues/142123)
