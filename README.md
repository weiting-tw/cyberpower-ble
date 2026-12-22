English | [繁體中文](README.zh-TW.md)

# CyberPower UPS Bluetooth

A Home Assistant integration for **CyberPower UPS units with Bluetooth LE** —
the ones the PowerPanel phone app talks to. It reads the UPS's status every 5
seconds over a connection that stays open, so a mains outage shows up within
seconds, and it controls the LED light bar on models that have one.

[繁體中文](README.zh-TW.md)

> This project is not affiliated with, endorsed by, or connected to CyberPower
> Systems, Inc. "CyberPower" and "PowerPanel" are used only to say which
> hardware and app this works with.

## Tested hardware

| Model | Firmware |
|---|---|
| GX150C2M | CR02602A4T14 |

Other CyberPower UPSes that advertise the same Bluetooth manufacturer ID
(`0x5043`) are discovered too, but have not been tried.

## Requirements

- Home Assistant **2024.11** or newer, with Bluetooth set up: a built-in
  adapter, a USB dongle, or an **ESPHome Bluetooth proxy** within range of the
  UPS. The integration connects through whichever of them can reach the UPS;
  there is nothing proxy-specific to configure.
- **One connection at a time.** The UPS most likely accepts a single Bluetooth
  connection, and this integration keeps its connection open. While Home
  Assistant is connected, the PowerPanel app cannot connect. To use the app,
  disable the integration's entry first (Settings → Devices & services →
  CyberPower UPS Bluetooth → ⋮ → Disable), and re-enable it afterwards.

## Install

### Via HACS

[![Open your Home Assistant instance and open this repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=weiting-tw&repository=cyberpower-ble&category=integration)

The button above opens this repository directly in your own Home Assistant.
Click **Download**, then restart Home Assistant.

Adding it by hand instead: HACS → ⋮ → **Custom repositories** → paste
`https://github.com/weiting-tw/cyberpower-ble`, category **Integration** → Add →
Download → restart.

### Manually

Copy `custom_components/cyberpower_ble/` into your `config/custom_components/`
and restart Home Assistant.

## Set it up

Home Assistant discovers the UPS by itself once it hears its Bluetooth
advertisement; confirm the discovered device under Settings → Devices &
services.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=cyberpower_ble)

Or: Settings → Devices & services → Add integration → **CyberPower UPS
Bluetooth**, and pick the UPS from the list. If the list is empty, check that
an adapter or proxy is in range and that the PowerPanel app is not connected.

## Entities

| Entity | What it shows |
|---|---|
| sensor: Input voltage, Output voltage | V |
| sensor: Input frequency, Output frequency | Hz (disabled by default) |
| sensor: Load | % of the rated power |
| sensor: Output power | W, worked out as load × the rated watts the UPS reports; only created when it reports a rating |
| sensor: Output current | A (disabled by default) |
| sensor: Battery level | % |
| sensor: Battery voltage | V (disabled by default) |
| sensor: Runtime | estimated minutes on battery |
| binary sensor: Utility power | on = mains power present (see *Known limits*) |
| binary sensor: Battery low, Overload, Charging | the UPS's own flags |
| binary sensor: Output | on = the UPS is powering its outlets |
| light: LEDs | the LED light bar: on/off, brightness, color, effect (only on models with LEDs) |
| number: Effect speed | the current effect's speed, 0 to its last level (only on models with LEDs) |

The status is read every 5 seconds. The light is read about every 30 seconds,
and right after every change made from Home Assistant.

## Safety

The UPS also accepts commands that **switch its output off** (whatever is
plugged into it loses power) and commands that **change its settings**. This
integration cannot send them: every command goes through an allowlist in
`protocol.py` that only permits status and information reads, light reads, and
the three LED commands (LEDs on/off, preview a light setting, save or discard
it). Anything else raises an error before it reaches Bluetooth.

There is no service or entity that turns the UPS output on or off or changes
UPS settings, and there will not be. Turning the **light** off only turns the
LEDs off.

## Known limits

- **The on-battery flag is unconfirmed.** *Utility power* reads a status bit
  whose meaning comes from the PowerPanel app's event table. It has not yet
  been observed during a real outage. If you see it work (or not) when the
  mains drops, please open an issue.
- **Colors are set for all LEDs at once.** Picking a color in Home Assistant
  gives every LED the same color. A per-LED pattern set elsewhere shows as the
  first LED's color.
- **Brightness has 80 steps.** Home Assistant's 1–255 is mapped to the UPS's
  levels 1–80; the lowest Home Assistant brightness is still level 1, never
  dark.
- Light changes made outside Home Assistant appear within about 30 seconds.

## Optional: an MQTT bridge instead

The integration needs no MQTT broker and no IP address: it talks to the UPS
through Home Assistant's own Bluetooth. If that Bluetooth cannot reach the UPS,
[`bridge/`](bridge/) has an alternative: a standalone script for a machine near
the UPS that publishes it to Home Assistant over MQTT. Use one or the other,
not both.

## Protocol

Commands are ASCII text plus a carriage return, written without response to
characteristic `0000ffe1`; each reply comes back as a notification on the same
characteristic and starts with `#`. The tested unit needed no login: reads and
light writes worked straight away, and writes are acknowledged with `#0`.

| Command | Used for |
|---|---|
| `D` | status: voltages, frequencies, load, current, battery, runtime, flags |
| `P2` / `P4` / `P9` | ratings / model, firmware, serial / feature bitmap (LEDs or not) |
| `L1` / `L7:0,0` | LEDs on or off / current light setting |
| `L4:0` / `L5:0,<mode>` | brightness range and modes / what each mode lets you change |
| `M1:0`, `M1:1` | LEDs off / on |
| `M2:…` | preview a light setting (reverts by itself after about 60 s) |
| `M3:1`, `M3:0` | save / discard the previewed setting |

See [CONTEXT.md](CONTEXT.md) for the words used throughout.

## Tests

None of the tests touch Bluetooth.

- `pytest` in the repository root runs the protocol and connection tests
  (needs `pytest` and `bleak`).
- `tests_ha/` runs the integration inside a test Home Assistant against a fake
  UPS. Install `pytest-homeassistant-custom-component`, then the requirements
  printed by `python tests_ha/bluetooth_requirements.py`, and run `pytest` from
  `tests_ha/`.

## License

MIT
