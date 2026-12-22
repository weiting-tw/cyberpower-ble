English | [繁體中文](README.zh-TW.md)

# BLE-to-MQTT bridge

For setups where Home Assistant's own Bluetooth cannot reach the UPS, but
another always-on machine can (a Mac mini, a Linux box, a Raspberry Pi next to
the UPS). The bridge keeps one Bluetooth connection to the UPS and exposes it
to Home Assistant through MQTT discovery: the same sensors, binary sensors,
light and effect speed as the integration.

If Home Assistant can reach the UPS (directly or through an ESPHome Bluetooth
proxy), use the integration instead. **Never run both**: the UPS appears to
accept one Bluetooth connection at a time.

It imports `protocol.py` and `device.py` from the integration, so the same
command allowlist applies: the bridge cannot switch the UPS output or change
its settings.

## Install

Requires Python 3.11+, a working Bluetooth adapter, and an MQTT broker that
Home Assistant uses (for example the Mosquitto add-on) with a login for the
bridge.

```sh
mkdir -p ~/.local/share/cyberpower-bridge && cd ~/.local/share/cyberpower-bridge
cp /path/to/cyberpower-ble/bridge/cyberpower_mqtt_bridge.py .
cp /path/to/cyberpower-ble/custom_components/cyberpower_ble/{protocol,device}.py .
python3 -m venv .venv && .venv/bin/pip install bleak paho-mqtt
```

Create `config.json` somewhere private (`chmod 600`; it holds the MQTT
password):

```json
{"mqtt_host": "homeassistant.local", "mqtt_username": "cyberpower-bridge", "mqtt_password": "..."}
```

Optional keys: `mqtt_port` (1883), `name` (advertised Bluetooth name,
`GX150C2M`), `address` (pin one UPS; on macOS this is a CoreBluetooth UUID,
not a MAC), `discovery_prefix` (`homeassistant`), `status_interval` (5 s),
`light_interval` (30 s).

Run it once in the foreground to check:

```sh
.venv/bin/python cyberpower_mqtt_bridge.py --config /path/to/config.json --debug
```

### Keep it running on macOS

A LaunchAgent (in `~/Library/LaunchAgents/`), loaded with
`launchctl bootstrap gui/$(id -u) <plist>`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.cyberpower-bridge</string>
  <key>ProgramArguments</key>
  <array>
    <string>/Users/YOU/.local/share/cyberpower-bridge/.venv/bin/python</string>
    <string>/Users/YOU/.local/share/cyberpower-bridge/cyberpower_mqtt_bridge.py</string>
    <string>--config</string><string>/Users/YOU/.config/cyberpower-bridge/config.json</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>/Users/YOU/.local/share/cyberpower-bridge/bridge.log</string>
  <key>StandardErrorPath</key><string>/Users/YOU/.local/share/cyberpower-bridge/bridge.log</string>
</dict>
</plist>
```

Keep the files outside `~/Documents`, `~/Desktop` and `~/Downloads`, which
macOS restricts for background processes. On macOS 26 a LaunchAgent set up
this way can use Bluetooth; if yours cannot, check System Settings → Privacy &
Security → Bluetooth.

On Linux, a systemd service running the same command works (BlueZ needs no
extra permission for the user in the `bluetooth` group).

## MQTT topics

| Topic | Content |
|---|---|
| `cyberpower_ble/bridge/availability` | `online`/`offline` (last will) |
| `cyberpower_ble/<id>/availability` | `online`/`offline` for the UPS connection |
| `cyberpower_ble/<id>/status` | JSON status, every `status_interval` |
| `cyberpower_ble/<id>/light`, `/light/set` | JSON light state and commands |
| `cyberpower_ble/<id>/speed`, `/speed/set` | Effect speed |
| `homeassistant/device/cyberpower_ble_<id>/config` | Discovery (retained) |

`<id>` is the UPS serial number in lower case. To remove the device from Home
Assistant after uninstalling, publish an empty retained message to the
discovery topic.
