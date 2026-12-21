"""CyberPower UPS Bluetooth protocol: command building and response parsing.

Pure functions only, no Home Assistant and no Bluetooth imports, so the same
module serves the integration, the MQTT bridge and the tests.

Commands are ASCII text followed by a carriage return, written without
response to the 0000ffe1 characteristic. Each reply arrives as one
notification on the same characteristic and starts with ``#``.

Only the commands matched by ``_SAFE_COMMAND`` can be sent. The UPS also
accepts commands that cut its output (connected equipment loses power) and
commands that change its settings; this module refuses to build them.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

CMD_CHAR_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"
MANUFACTURER_ID = 0x5043  # "CP" little-endian, seen in the UPS's advertisement

# Reads (status, info, light) and the three light writes: M1 on/off,
# M2 preview, M3 save/discard. Anything else raises UnsafeCommandError.
# M2 only takes the fields this code produces: per-LED colors (A/B/C), mode
# (G), speed (I) and brightness (L). ASCII-only and length-capped.
_SAFE_COMMAND = re.compile(
    r"(?:D|P2|P4|P9|L1|L2|L4:\d|L5:\d,\d{1,2}|L6:\d,\d{1,2}|L7:\d,\d"
    r"|M1:[01]|M3:[01]|M2:\d,\d[ABCGIL0-9,]+Z\d{1,3})",
    re.ASCII,
)
MAX_COMMAND_LENGTH = 128

ACK = "#0"

# Light modes, numbered as the UPS numbers them. 0 means "LEDs off" and is
# not offered as an effect; M1 switches the LEDs instead.
MODE_NAMES: dict[int, str] = {
    1: "Zen",
    2: "Chasing Unicorns",
    3: "Disco",
    4: "Flow",
    5: "Respawn",
    6: "Slow Roll",
    7: "Shuffle",
    8: "Cylon Eye",
    9: "Solid",
    10: "Pulse",
}

# Bit positions in the 40-bit S field of the D status reply, counted from the
# most significant bit of the first byte. Every byte's own top bit is always
# set (bits 0, 8, 16, 24, 32) and carries no meaning.
FLAG_UTILITY_FAILURE = 1  # running on battery
FLAG_BATTERY_CRITICAL = 2
FLAG_BATTERY_FULL = 17
FLAG_CHARGING = 19
FLAG_DISCHARGING = 20
FLAG_BATTERY_MISSING = 23
FLAG_OVERLOAD = 29
FLAG_OUTPUT_OFF = 33
FLAG_RUNTIME_LOW = 34

LED_SUPPORT_BIT = 46  # in the P9 feature bitmap


class UnsafeCommandError(ValueError):
    """The command is not on the allowlist."""


class ProtocolError(ValueError):
    """A reply could not be parsed."""


def encode(command: str) -> bytes:
    """Return the bytes to write for an allowlisted command."""
    if len(command) > MAX_COMMAND_LENGTH or not _SAFE_COMMAND.fullmatch(command):
        raise UnsafeCommandError(command)
    return (command + "\r").encode("ascii")


def checksum(text: str) -> int:
    """Sum of the ASCII bytes modulo 256, as used after ``Z``."""
    return sum(text.encode("ascii")) % 256


def light_preview(params: str, zone: int = 0, profile: int = 0) -> str:
    """Build an M2 command that previews ``params`` until M3 saves or discards it.

    The UPS restores the saved setting by itself about 60 seconds after the
    last M2 unless ``M3:1`` follows.
    """
    body = f"M2:{zone},{profile}{params}Z"
    command = body + str(checksum(body))
    encode(command)  # validate
    return command


def color_params(hue: int, saturation: int, count: int) -> str:
    """M2 parameters that give all ``count`` LEDs the same color at full value."""
    if count < 1:
        raise ValueError("this mode has no colors")
    hue = max(0, min(359, round(hue)))
    saturation = max(0, min(100, round(saturation)))
    return (
        "A" + ",".join([str(hue)] * count)
        + "B" + ",".join([str(saturation)] * count)
        + "C" + ",".join(["100"] * count)
    )


def _strip(reply: bytes) -> bytes:
    if not reply.startswith(b"#"):
        raise ProtocolError(f"reply does not start with '#': {reply[:20]!r}")
    return reply[1:].rstrip(b"\r")


def _text(reply: bytes) -> str:
    try:
        return _strip(reply).decode("ascii")
    except UnicodeDecodeError as err:
        raise ProtocolError(f"reply is not ASCII: {reply[:20]!r}") from err


def _int(raw: str) -> int:
    try:
        return int(raw)
    except ValueError as err:
        raise ProtocolError(f"not a number: {raw!r}") from err


@dataclass(frozen=True)
class Status:
    """The D status reply."""

    input_voltage: float | None
    input_frequency: float | None
    output_voltage: float | None
    output_frequency: float | None
    load: int | None  # percent of rated power
    output_current: float | None
    battery_voltage: float | None
    battery_level: int | None  # percent
    runtime: int | None  # minutes
    flags: int | None  # 40-bit S field

    def flag(self, bit: int) -> bool | None:
        if self.flags is None:
            return None
        return bool((self.flags >> (39 - bit)) & 1)

    @property
    def on_battery(self) -> bool | None:
        return self.flag(FLAG_UTILITY_FAILURE)

    @property
    def battery_low(self) -> bool | None:
        return self.flag(FLAG_BATTERY_CRITICAL)

    @property
    def overloaded(self) -> bool | None:
        return self.flag(FLAG_OVERLOAD)

    @property
    def output_on(self) -> bool | None:
        off = self.flag(FLAG_OUTPUT_OFF)
        return None if off is None else not off

    @property
    def charging(self) -> bool | None:
        return self.flag(FLAG_CHARGING)


_STATUS_FIELDS = {
    "I": ("input_voltage", float),
    "F": ("input_frequency", float),
    "O": ("output_voltage", float),
    "H": ("output_frequency", float),
    "L": ("load", int),
    "Q": ("output_current", float),
    "V": ("battery_voltage", float),
    "B": ("battery_level", int),
    "R": ("runtime", lambda v: int(float(v))),
}


def parse_status(reply: bytes) -> Status:
    """Parse the D reply: letter-value pairs plus two raw binary fields.

    ``S`` is followed by 5 raw flag bytes and ``W`` by 2 raw bytes. They are
    taken by position, because their values can be any byte, letters and
    carriage returns included.
    """
    data = _strip(reply)
    values: dict[str, object] = {}
    flags = None
    i = 0
    while i < len(data):
        letter = chr(data[i])
        if letter == "S":
            if i + 6 > len(data):
                raise ProtocolError("S field is truncated")
            flags = int.from_bytes(data[i + 1 : i + 6], "big")
            i += 6
            continue
        if letter == "W":
            i += 3
            continue
        j = i + 1
        while j < len(data) and chr(data[j]) in "0123456789.-":
            j += 1
        if letter in _STATUS_FIELDS and j > i + 1:
            name, conv = _STATUS_FIELDS[letter]
            try:
                values[name] = conv(data[i + 1 : j].decode("ascii"))
            except (ValueError, OverflowError) as err:
                raise ProtocolError(f"bad {letter} value in status") from err
            if not math.isfinite(values[name]):
                raise ProtocolError(f"bad {letter} value in status")
        # Letters the app itself ignores (C, J, E, ...) are skipped.
        i = max(j, i + 1)
    if "input_voltage" not in values or flags is None:
        raise ProtocolError("not a status reply")
    return Status(
        flags=flags,
        **{name: values.get(name) for name, _ in _STATUS_FIELDS.values()},
    )


@dataclass(frozen=True)
class LightState:
    """An L7 (current) or L6 (stored per mode) reply."""

    mode: int | None
    brightness: int | None
    speed: int | None
    direction: int | None
    hues: tuple[int, ...]
    saturations: tuple[int, ...]
    values: tuple[int, ...]


def _fields(text: str) -> dict[str, list[int]]:
    return {
        letter: [_int(x) for x in raw.split(",") if x]
        for letter, raw in re.findall(r"([A-Z])([-\d,]*)", text, re.ASCII)
    }


def parse_switch(reply: bytes) -> bool:
    """An L1 reply: whether the LEDs are on."""
    text = _text(reply)
    if text not in ("0", "1"):
        raise ProtocolError(f"not an on/off reply: {reply[:20]!r}")
    return text == "1"


def parse_light(reply: bytes) -> LightState:
    """Parse L7/L6. Both always end in ``Z<checksum>``; the checksum is also
    what tells a light reply apart from a stray ack or status packet."""
    text = _text(reply)
    body, z, given = text.rpartition("Z")
    if not z or not given.isdigit() or int(given) != checksum(body + "Z"):
        raise ProtocolError(f"not a valid light reply: {reply[:20]!r}")
    f = _fields(text)

    def one(letter: str) -> int | None:
        return f[letter][0] if f.get(letter) else None

    return LightState(
        mode=one("G"),
        brightness=one("L"),
        speed=one("I"),
        direction=one("H"),
        hues=tuple(f.get("A", ())),
        saturations=tuple(f.get("B", ())),
        values=tuple(f.get("C", ())),
    )


@dataclass(frozen=True)
class ModeInfo:
    """An L5 reply: what a mode lets you change."""

    has_direction: bool
    speed_levels: int
    color_count: int


def parse_mode_info(reply: bytes) -> ModeInfo:
    f = _fields(_text(reply))
    if not f.get("I") or not f.get("J"):
        raise ProtocolError(f"not a mode reply: {reply[:20]!r}")
    return ModeInfo(
        has_direction="H" in f,
        speed_levels=(f.get("I") or [0])[0],
        color_count=(f.get("J") or [0])[0],
    )


@dataclass(frozen=True)
class ZoneInfo:
    """An L4 reply: brightness range and supported modes of a zone."""

    brightness_max: int
    modes: tuple[int, ...]


def parse_zone_info(reply: bytes) -> ZoneInfo:
    """Parse L4. ``G`` is followed by raw bitmap bytes separated by commas.

    In each bitmap byte the top bit is a marker and the other 7 bits are
    modes in order; element 0 (LEDs off) never counts as a mode.
    """
    data = _strip(reply)
    g = data.find(b"G")
    if g < 0:
        raise ProtocolError("L4 reply has no G field")
    end = g + 1
    while end < len(data) and (data[end] >= 0x80 or data[end] == 0x2C):
        end += 1
    bits = "".join(f"{b:08b}"[1:] for b in data[g + 1 : end] if b != 0x2C)
    modes = tuple(i for i, bit in enumerate(bits) if bit == "1" and i in MODE_NAMES)
    levels = re.search(rb"L(\d+)", data[end:])
    if not levels or int(levels.group(1)) < 2:
        raise ProtocolError("L4 reply has no usable L field")
    return ZoneInfo(brightness_max=int(levels.group(1)) - 1, modes=modes)


@dataclass(frozen=True)
class DeviceInfo:
    model: str
    firmware: str
    serial: str
    rated_va: int | None
    rated_watts: int | None


def parse_device_info(p4: bytes, p2: bytes) -> DeviceInfo:
    parts = _text(p4).split(",")
    rated = _text(p2).split(",")

    def num(i: int) -> int | None:
        try:
            return int(rated[i])
        except (IndexError, ValueError):
            return None

    return DeviceInfo(
        model=parts[0] if parts else "",
        firmware=parts[1] if len(parts) > 1 else "",
        serial=parts[2] if len(parts) > 2 else "",
        rated_va=num(0),
        rated_watts=num(1),
    )


def supports_leds(p9: bytes) -> bool:
    """Bit 46 of the P9 feature bitmap, counted the way the app counts it.

    The app turns the bytes into a binary string without leading zeros and
    indexes into that string, so the count starts at the first set bit.
    """
    bits = bin(int.from_bytes(_strip(p9), "big"))[2:]
    return len(bits) > LED_SUPPORT_BIT and bits[LED_SUPPORT_BIT] == "1"


def is_ack(reply: bytes) -> bool:
    return reply.rstrip(b"\r") == ACK.encode()
