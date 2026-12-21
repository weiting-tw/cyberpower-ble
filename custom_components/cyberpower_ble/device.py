"""One connection to one UPS: send a command, wait for its reply.

No Home Assistant imports: the MQTT bridge uses this module too. Home
Assistant passes its own ``connector`` (bleak-retry-connector through
whatever adapter or proxy can reach the UPS); the bridge uses plain bleak.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from bleak import BleakClient
from bleak.backends.device import BLEDevice

try:
    from . import protocol as p
except ImportError:  # loaded as a top-level module by the MQTT bridge
    import protocol as p  # type: ignore[no-redef]

_LOGGER = logging.getLogger(__name__)

REPLY_TIMEOUT = 3.0

Connector = Callable[[BLEDevice, Callable[[BleakClient], None]], Awaitable[BleakClient]]


async def _bleak_connect(
    device: BLEDevice, disconnected: Callable[[BleakClient], None]
) -> BleakClient:
    client = BleakClient(device, disconnected_callback=disconnected, timeout=30)
    await client.connect()
    return client


class CommandRejected(Exception):
    """The UPS did not acknowledge a write."""


@dataclass(frozen=True)
class LightCapabilities:
    zone: p.ZoneInfo
    modes: dict[int, p.ModeInfo]


@dataclass(frozen=True)
class Light:
    on: bool
    state: p.LightState


class CyberPowerUps:
    def __init__(
        self,
        device: BLEDevice,
        connector: Connector | None = None,
        on_disconnect: Callable[[], None] | None = None,
    ) -> None:
        self._device = device
        self._connector = connector or _bleak_connect
        self._on_disconnect = on_disconnect
        self._client: BleakClient | None = None
        self._replies: asyncio.Queue[bytes] = asyncio.Queue()
        self._lock = asyncio.Lock()

    @property
    def address(self) -> str:
        return self._device.address

    @property
    def connected(self) -> bool:
        return self._client is not None and self._client.is_connected

    def set_ble_device(self, device: BLEDevice) -> None:
        """Use a newer BLEDevice (another adapter or proxy may now be closer)."""
        self._device = device

    def _disconnected(self, _client: BleakClient) -> None:
        _LOGGER.debug("%s disconnected", self.address)
        self._client = None
        if self._on_disconnect:
            self._on_disconnect()

    def _notified(self, _sender, data: bytearray) -> None:
        self._replies.put_nowait(bytes(data))

    async def _ensure_connected(self) -> BleakClient:
        if self._client is not None and self._client.is_connected:
            return self._client
        client = await self._connector(self._device, self._disconnected)
        await client.start_notify(p.CMD_CHAR_UUID, self._notified)
        self._client = client
        return client

    async def disconnect(self) -> None:
        async with self._lock:
            client, self._client = self._client, None
            if client is not None and client.is_connected:
                await client.disconnect()

    async def send(self, command: str, timeout: float = REPLY_TIMEOUT) -> bytes:
        """Send one allowlisted command and return its reply."""
        data = p.encode(command)
        async with self._lock:
            client = await self._ensure_connected()
            while not self._replies.empty():
                self._replies.get_nowait()
            await client.write_gatt_char(p.CMD_CHAR_UUID, data, response=False)
            return await asyncio.wait_for(self._replies.get(), timeout)

    async def _write(self, command: str) -> None:
        reply = await self.send(command)
        if not p.is_ack(reply):
            raise CommandRejected(f"{command}: {reply!r}")

    async def read_status(self) -> p.Status:
        return p.parse_status(await self.send("D"))

    async def read_device_info(self) -> tuple[p.DeviceInfo, bool]:
        """Model, firmware, ratings, and whether the UPS has controllable LEDs."""
        info = p.parse_device_info(await self.send("P4"), await self.send("P2"))
        return info, p.supports_leds(await self.send("P9"))

    async def read_light_capabilities(self) -> LightCapabilities:
        zone = p.parse_zone_info(await self.send("L4:0"))
        modes = {m: p.parse_mode_info(await self.send(f"L5:0,{m}")) for m in zone.modes}
        return LightCapabilities(zone=zone, modes=modes)

    async def read_light(self) -> Light:
        on = (await self.send("L1")).rstrip(b"\r") == b"#1"
        return Light(on=on, state=p.parse_light(await self.send("L7:0,0")))

    async def set_power(self, on: bool) -> None:
        await self._write("M1:1" if on else "M1:0")

    async def set_light(
        self,
        *,
        mode: int | None = None,
        brightness: int | None = None,
        speed: int | None = None,
        hue_saturation: tuple[float, float] | None = None,
        color_count: int = 0,
    ) -> None:
        """Preview each change, then save them all with one M3:1.

        On a rejected preview the pending changes are discarded (M3:0) so the
        UPS does not keep a half-applied setting until its own timeout.
        """
        previews = []
        if mode is not None:
            previews.append(f"G{mode}")
        if brightness is not None:
            previews.append(f"L{brightness}")
        if speed is not None:
            previews.append(f"I{speed}")
        if hue_saturation is not None and color_count > 0:
            previews.append(p.color_params(*hue_saturation, color_count))
        if not previews:
            return
        try:
            for params in previews:
                await self._write(p.light_preview(params))
        except (CommandRejected, asyncio.TimeoutError):
            try:
                await self.send("M3:0")
            except asyncio.TimeoutError:
                pass
            raise
        await self._write("M3:1")
