#!/usr/bin/env python3
"""Bridge a CyberPower Bluetooth UPS to Home Assistant over MQTT.

For homes where Home Assistant's own Bluetooth cannot reach the UPS but
another always-on machine can. The machine running this keeps one Bluetooth
connection to the UPS, publishes its status and light through MQTT discovery,
and turns Home Assistant's light and speed commands into UPS commands.

Uses the same protocol.py and device.py as the integration, so the command
allowlist applies here too: nothing this bridge does can switch the UPS
output or change its settings.

    python cyberpower_mqtt_bridge.py --config config.json

config.json (keep it private, it holds the MQTT password):

    {"mqtt_host": "192.168.1.10", "mqtt_username": "...", "mqtt_password": "..."}

Optional keys: mqtt_port (1883), name (advertised name, "GX150C2M"),
address (Bluetooth address; on macOS a CoreBluetooth UUID), discovery_prefix
("homeassistant"), status_interval (5 s), light_interval (30 s).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import pathlib
import signal
import sys

HERE = pathlib.Path(__file__).resolve().parent
# Installed layout: protocol.py and device.py copied next to this file.
# Repository layout: they live in the integration's folder.
for path in (HERE, HERE.parent / "custom_components" / "cyberpower_ble"):
    if (path / "protocol.py").exists():
        sys.path.insert(0, str(path))
        break

import device as dv  # noqa: E402
import paho.mqtt.client as mqtt  # noqa: E402
import protocol as p  # noqa: E402
from bleak import BleakScanner  # noqa: E402

_LOGGER = logging.getLogger("cyberpower_bridge")

BRIDGE_AVAILABILITY = "cyberpower_ble/bridge/availability"
ORIGIN = {"name": "cyberpower-ble bridge", "url": "https://github.com/Weiting-tw/cyberpower-ble"}
RETRY_DELAYS = (5, 10, 30, 60)

# (key in the status JSON, name, device_class, unit, enabled by default)
SENSORS = [
    ("input_voltage", "Input voltage", "voltage", "V", True),
    ("output_voltage", "Output voltage", "voltage", "V", True),
    ("input_frequency", "Input frequency", "frequency", "Hz", False),
    ("output_frequency", "Output frequency", "frequency", "Hz", False),
    ("load", "Load", None, "%", True),
    ("output_power", "Output power", "power", "W", True),
    ("output_current", "Output current", "current", "A", False),
    ("battery_level", "Battery", "battery", "%", True),
    ("battery_voltage", "Battery voltage", "voltage", "V", False),
    ("runtime", "Runtime", "duration", "min", True),
]
# (key, name, device_class, template giving ON/OFF)
BINARY_SENSORS = [
    # The on-battery flag comes from the app's event table; it has not yet
    # been seen in a real outage.
    ("utility_power", "Utility power", "power", "{{ 'OFF' if value_json.on_battery else 'ON' }}"),
    ("battery_low", "Battery low", "battery", "{{ 'ON' if value_json.battery_low else 'OFF' }}"),
    ("overload", "Overload", "problem", "{{ 'ON' if value_json.overloaded else 'OFF' }}"),
    ("output", "Output", "power", "{{ 'ON' if value_json.output_on else 'OFF' }}"),
    ("charging", "Charging", "battery_charging", "{{ 'ON' if value_json.charging else 'OFF' }}"),
]


class Bridge:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.prefix = cfg.get("discovery_prefix", "homeassistant")
        self.status_interval = float(cfg.get("status_interval", 5))
        self.light_every = max(1, round(float(cfg.get("light_interval", 30)) / self.status_interval))
        self.loop = asyncio.get_running_loop()
        self.commands: asyncio.Queue[tuple[str, bytes]] = asyncio.Queue()
        self.ups: dv.CyberPowerUps | None = None
        self.info: p.DeviceInfo | None = None
        self.caps: dv.LightCapabilities | None = None
        self.light: dv.Light | None = None
        self.base: str | None = None
        self.discovery: str | None = None

        self.mqtt = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="cyberpower-ble-bridge")
        self.mqtt.username_pw_set(cfg.get("mqtt_username"), cfg.get("mqtt_password"))
        self.mqtt.reconnect_delay_set(min_delay=1, max_delay=60)
        # The will has to be set before connecting, when the UPS (and so its
        # topic) is not known yet: one topic for the bridge itself, another
        # per UPS, and discovery requires both to be online.
        self.mqtt.will_set(BRIDGE_AVAILABILITY, "offline", qos=1, retain=True)
        self.mqtt.on_connect = self._mqtt_connected
        self.mqtt.on_message = self._mqtt_message

    # --- MQTT (paho runs its own thread; hand everything to the asyncio loop)

    def _mqtt_connected(self, client, _userdata, _flags, reason_code, _properties) -> None:
        if reason_code.is_failure:
            _LOGGER.error("MQTT connection refused: %s", reason_code)
            return
        _LOGGER.info("MQTT connected")
        client.publish(BRIDGE_AVAILABILITY, "online", qos=1, retain=True)
        client.subscribe(f"{self.prefix}/status")
        if self.base:
            client.subscribe(f"{self.base}/+/set")
            self.loop.call_soon_threadsafe(self._announce)

    def _mqtt_message(self, _client, _userdata, msg) -> None:
        self.loop.call_soon_threadsafe(self.commands.put_nowait, (msg.topic, msg.payload))

    def _publish(self, topic: str, payload, retain: bool = False) -> None:
        if not isinstance(payload, (str, bytes)):
            payload = json.dumps(payload, separators=(",", ":"))
        self.mqtt.publish(topic, payload, qos=1, retain=retain)

    def _announce(self) -> None:
        """Publish discovery, availability and the last known states."""
        if not self.discovery:
            return
        self._publish(self.discovery, self._discovery_payload(), retain=True)
        self._publish(f"{self.base}/availability", "online" if self.ups and self.ups.connected else "offline", retain=True)
        if self.light:
            self._publish_light()

    # --- Discovery

    def _discovery_payload(self) -> dict:
        assert self.info and self.base
        uid = self.base.replace("/", "_")
        cmps: dict[str, dict] = {}
        for key, name, dclass, unit, enabled in SENSORS:
            if key == "output_power" and not self.info.rated_watts:
                continue
            c = {"p": "sensor", "name": name, "unique_id": f"{uid}_{key}", "stat_t": f"{self.base}/status",
                 "val_tpl": f"{{{{ value_json.{key} }}}}", "unit_of_meas": unit, "stat_cla": "measurement"}
            if dclass:
                c["dev_cla"] = dclass
            if not enabled:
                c["en"] = False
            cmps[key] = c
        for key, name, dclass, tpl in BINARY_SENSORS:
            cmps[key] = {"p": "binary_sensor", "name": name, "unique_id": f"{uid}_{key}", "dev_cla": dclass,
                         "stat_t": f"{self.base}/status", "val_tpl": tpl}
        if self.caps:
            cmps["light"] = {
                "p": "light", "schema": "json", "name": "Light", "unique_id": f"{uid}_light",
                "stat_t": f"{self.base}/light", "cmd_t": f"{self.base}/light/set",
                "brightness": True, "brightness_scale": self.caps.zone.brightness_max,
                "supported_color_modes": ["hs"], "effect": True,
                "effect_list": [p.MODE_NAMES[m] for m in self.caps.zone.modes],
            }
            top_speed = max((m.speed_levels for m in self.caps.modes.values()), default=1) - 1
            if top_speed > 0:
                cmps["speed"] = {
                    "p": "number", "name": "Effect speed", "unique_id": f"{uid}_speed", "ent_cat": "config",
                    "stat_t": f"{self.base}/speed", "cmd_t": f"{self.base}/speed/set",
                    "min": 0, "max": top_speed, "step": 1, "mode": "slider", "icon": "mdi:speedometer",
                }
        return {
            "dev": {"ids": [uid], "name": f"CyberPower {self.info.model}", "mf": "CyberPower",
                    "mdl": self.info.model, "sw": self.info.firmware},
            "o": ORIGIN,
            "avty": [{"t": BRIDGE_AVAILABILITY}, {"t": f"{self.base}/availability"}],
            "avty_mode": "all",
            "cmps": cmps,
        }

    # --- States

    def _publish_status(self, s: p.Status) -> None:
        watts = self.info.rated_watts if self.info else None
        self._publish(f"{self.base}/status", {
            "input_voltage": s.input_voltage, "output_voltage": s.output_voltage,
            "input_frequency": s.input_frequency, "output_frequency": s.output_frequency,
            "load": s.load, "output_current": s.output_current,
            "output_power": round(s.load * watts / 100) if s.load is not None and watts else None,
            "battery_level": s.battery_level, "battery_voltage": s.battery_voltage, "runtime": s.runtime,
            "on_battery": s.on_battery, "battery_low": s.battery_low, "overloaded": s.overloaded,
            "output_on": s.output_on, "charging": s.charging,
        })

    def _mode_info(self, mode: int | None) -> p.ModeInfo | None:
        return self.caps.modes.get(mode) if self.caps and mode is not None else None

    def _publish_light(self) -> None:
        light = self.light
        st = light.state
        payload: dict = {"state": "ON" if light.on else "OFF", "brightness": st.brightness,
                         "effect": p.MODE_NAMES.get(st.mode), "color_mode": "hs"}
        mi = self._mode_info(st.mode)
        if mi and mi.color_count and st.hues and st.saturations:
            payload["color"] = {"h": st.hues[0], "s": st.saturations[0]}
        self._publish(f"{self.base}/light", payload)
        if st.speed is not None:
            self._publish(f"{self.base}/speed", str(st.speed))

    async def _refresh_light(self) -> None:
        self.light = await self.ups.read_light()
        self._publish_light()

    # --- Commands from Home Assistant

    async def _handle(self, topic: str, payload: bytes) -> None:
        if topic == f"{self.prefix}/status":
            if payload == b"online":  # Home Assistant restarted
                self._announce()
            return
        if not self.caps or not self.light:
            return
        _LOGGER.info("command %s: %s", topic, payload.decode(errors="replace")[:200])
        if topic == f"{self.base}/light/set":
            await self._handle_light(json.loads(payload))
        elif topic == f"{self.base}/speed/set":
            await self.ups.set_light(speed=int(float(payload)))
        else:
            return
        await self._refresh_light()

    async def _handle_light(self, cmd: dict) -> None:
        if cmd.get("state") == "OFF":
            await self.ups.set_power(False)
            return
        if not self.light.on:
            await self.ups.set_power(True)
        mode = None
        if "effect" in cmd:
            mode = next((m for m, n in p.MODE_NAMES.items() if n == cmd["effect"]), None)
            if mode not in self.caps.zone.modes:
                _LOGGER.warning("unknown effect %r", cmd["effect"])
                mode = None
        target = self._mode_info(mode if mode is not None else self.light.state.mode)
        brightness = cmd.get("brightness")
        if brightness is not None:
            brightness = max(0, min(self.caps.zone.brightness_max, int(brightness)))
        color = cmd.get("color")
        hs = (color["h"], color["s"]) if color and "h" in color and "s" in color else None
        await self.ups.set_light(mode=mode, brightness=brightness, hue_saturation=hs,
                                 color_count=target.color_count if target else 0)

    # --- Bluetooth session

    async def _find(self):
        address, name = self.cfg.get("address"), self.cfg.get("name", "GX150C2M")
        if address:
            return await BleakScanner.find_device_by_address(address, timeout=30)
        return await BleakScanner.find_device_by_name(name, timeout=30)

    async def session(self) -> None:
        ble = await self._find()
        if ble is None:
            raise RuntimeError("UPS not found")
        self.ups = dv.CyberPowerUps(ble)
        self.info, has_leds = await self.ups.read_device_info()
        self.caps = await self.ups.read_light_capabilities() if has_leds else None
        uid = "".join(ch for ch in (self.info.serial or ble.address) if ch.isalnum()).lower()
        self.base = f"cyberpower_ble/{uid}"
        self.discovery = f"{self.prefix}/device/cyberpower_ble_{uid}/config"
        if self.caps:
            self.light = await self.ups.read_light()
        self.mqtt.subscribe(f"{self.base}/+/set")
        self._announce()
        _LOGGER.info("connected to %s (%s)", self.info.model, self.info.firmware)

        tick = 0
        while True:
            self._publish_status(await self.ups.read_status())
            if self.caps and tick % self.light_every == 0:
                await self._refresh_light()
            tick += 1
            deadline = self.loop.time() + self.status_interval
            while (left := deadline - self.loop.time()) > 0:
                try:
                    topic, payload = await asyncio.wait_for(self.commands.get(), left)
                except asyncio.TimeoutError:
                    break
                try:
                    await self._handle(topic, payload)
                except (dv.CommandRejected, ValueError, KeyError) as err:
                    _LOGGER.warning("command on %s failed: %s", topic, err)

    async def run(self) -> None:
        self.mqtt.connect_async(self.cfg["mqtt_host"], int(self.cfg.get("mqtt_port", 1883)), keepalive=60)
        self.mqtt.loop_start()
        failures = 0
        try:
            while True:
                try:
                    await self.session()
                except asyncio.CancelledError:
                    raise
                except Exception as err:  # noqa: BLE001 - keep the bridge alive, retry
                    delay = RETRY_DELAYS[min(failures, len(RETRY_DELAYS) - 1)]
                    failures += 1
                    _LOGGER.warning("UPS session ended (%s: %s); retrying in %ss", type(err).__name__, err, delay)
                    if self.base:
                        self._publish(f"{self.base}/availability", "offline", retain=True)
                    if self.ups:
                        try:
                            await self.ups.disconnect()
                        except Exception:  # noqa: BLE001
                            pass
                    await asyncio.sleep(delay)
                else:
                    failures = 0
        finally:
            if self.base:
                self._publish(f"{self.base}/availability", "offline", retain=True)
            self._publish(BRIDGE_AVAILABILITY, "offline", retain=True)
            if self.ups:
                await self.ups.disconnect()
            await asyncio.sleep(0.5)  # let paho send the offline messages
            self.mqtt.loop_stop()
            self.mqtt.disconnect()


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, type=pathlib.Path)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    bridge = Bridge(json.loads(args.config.read_text()))
    task = asyncio.current_task()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, task.cancel)
    try:
        await bridge.run()
    except asyncio.CancelledError:
        _LOGGER.info("stopped")


if __name__ == "__main__":
    asyncio.run(main())
