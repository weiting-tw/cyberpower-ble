"""Protocol tests against replies in a GX150C2M's format.

The layout of each reply is the unit's own; the readings, the light
settings and the serial number are made up.
"""

import pytest

from conftest import protocol as p

STATUS = bytes.fromhex(
    "23493132302e304f3132302e304c3132423130305632372e304636302e304836302e"
    "30523630433051312e304a3830453830538084c088805700000d"
)
L7_PULSE = b"#A200,0,0,0,0,0,0,0B100,100,100,100,100,100,100,0C100,0,0,0,0,0,0,0G10H0I1K0L80Z111\r"
L7_WHITE = b"#A0,0,0,0,0,0,0,0B0,0,0,0,0,0,0,0C100,100,100,100,100,100,100,100G9H0I1K0L80Z229\r"
L4 = bytes.fromhex("2341333630423130314331303147ff2cf84c38310d")
P9 = bytes.fromhex("23d9d3d08080820d")
P2 = b"#1500,1000,120,57,63,12.5\r"
P4 = b"#GX150C2M,CR02602A4T14,TEST00000000,CyberPower Systems Inc.,,\r"


@pytest.mark.parametrize(
    "command",
    ["D", "P2", "P4", "P9", "L1", "L2", "L4:0", "L5:0,9", "L6:0,10", "L7:0,0",
     "M1:0", "M1:1", "M3:0", "M3:1", "M2:0,0G10Z71"],
)
def test_allowlisted_commands_encode(command):
    assert p.encode(command) == (command + "\r").encode()


@pytest.mark.parametrize(
    "command",
    ["S.1", "W.1", "S", "W", "C1:0", "P1", "M2:0,0S1Z0", "M2:0,0K1Z0", "D\rS.1",
     "M1:2", "", "ddaa", "L7:0,0\r"],
)
def test_other_commands_are_refused(command):
    with pytest.raises(p.UnsafeCommandError):
        p.encode(command)


@pytest.mark.parametrize(
    ("params", "expected"),
    # All three were accepted (#0) by the real UPS.
    [("G10", "M2:0,0G10Z71"), ("L40", "M2:0,0L40Z79"), ("L80", "M2:0,0L80Z83")],
)
def test_light_preview_checksum(params, expected):
    assert p.light_preview(params) == expected


def test_color_params_all_leds_same_color():
    assert p.color_params(0, 0, 3) == "A0,0,0B0,0,0C100,100,100"
    assert p.color_params(400, -5, 1) == "A359B0C100"
    with pytest.raises(ValueError):
        p.color_params(10, 10, 0)


def test_white_preview_fits_the_allowlist():
    command = p.light_preview(p.color_params(0, 0, 8))
    assert command.startswith("M2:0,0A0,0,0,0,0,0,0,0B")


def test_parse_status_capture():
    s = p.parse_status(STATUS)
    assert s.input_voltage == 120.0
    assert s.output_voltage == 120.0
    assert s.input_frequency == 60.0
    assert s.output_frequency == 60.0
    assert s.load == 12
    assert s.battery_level == 100
    assert s.battery_voltage == 27.0
    assert s.runtime == 60
    assert s.output_current == 1.0
    # Flags: on mains power, output on, battery full.
    assert s.on_battery is False
    assert s.battery_low is False
    assert s.overloaded is False
    assert s.output_on is True
    assert s.charging is False
    assert s.flag(p.FLAG_BATTERY_FULL) is True


def _status_with_flags(flag_bytes: bytes) -> bytes:
    return b"#I0.0O0.0L0B50V24.0R10S" + flag_bytes + b"W\x00\x00\r"


def test_flags_are_read_by_position_even_if_they_look_like_text():
    # 0x0d and "L" inside the flag bytes must not end or confuse the parse.
    s = p.parse_status(_status_with_flags(bytes([0xC0, 0x0D, 0x4C, 0x80, 0x80])))
    assert s.on_battery is True
    assert s.battery_level == 50
    assert s.load == 0


@pytest.mark.parametrize(
    ("bit", "prop", "expected"),
    [(p.FLAG_UTILITY_FAILURE, "on_battery", True),
     (p.FLAG_BATTERY_CRITICAL, "battery_low", True),
     (p.FLAG_OVERLOAD, "overloaded", True),
     (p.FLAG_OUTPUT_OFF, "output_on", False),
     (p.FLAG_CHARGING, "charging", True)],
)
def test_each_flag_maps_to_its_property(bit, prop, expected):
    value = 0x8080808080 | (1 << (39 - bit))
    s = p.parse_status(_status_with_flags(value.to_bytes(5, "big")))
    assert getattr(s, prop) is expected


def test_non_status_reply_is_rejected():
    with pytest.raises(p.ProtocolError):
        p.parse_status(b"#0\r")


def test_parse_light_captures():
    pulse = p.parse_light(L7_PULSE)
    assert (pulse.mode, pulse.brightness, pulse.speed, pulse.direction) == (10, 80, 1, 0)
    assert pulse.hues[0] == 200 and len(pulse.hues) == 8
    white = p.parse_light(L7_WHITE)
    assert white.mode == 9
    assert set(white.saturations) == {0}
    assert set(white.values) == {100}


def test_parse_light_checksum_mismatch():
    with pytest.raises(p.ProtocolError):
        p.parse_light(L7_PULSE.replace(b"L80", b"L70"))


def test_parse_mode_info():
    assert p.parse_mode_info(b"#H2I5J8K2\r") == p.ModeInfo(True, 5, 8)
    assert p.parse_mode_info(b"#I5J8\r") == p.ModeInfo(False, 5, 8)
    assert p.parse_mode_info(b"#H2I5J0\r").color_count == 0


def test_parse_zone_info_capture():
    z = p.parse_zone_info(L4)
    assert z.brightness_max == 80
    assert z.modes == tuple(range(1, 11))


def test_device_info_and_features():
    info = p.parse_device_info(P4, P2)
    assert info.model == "GX150C2M"
    assert info.firmware == "CR02602A4T14"
    assert (info.rated_va, info.rated_watts) == (1500, 1000)
    assert p.supports_leds(P9) is True
    assert p.supports_leds(b"#\x80\r") is False


def test_ack():
    assert p.is_ack(b"#0")
    assert p.is_ack(b"#0\r")
    assert not p.is_ack(b"#-3")


@pytest.mark.parametrize(
    "command",
    ["D\n", "L4:\u0663", "M2:0,0D1E1F1Z0", "M2:0,0H1Z0", "M2:0,0" + "A1," * 60 + "Z0"],
)
def test_allowlist_rejects_newline_unicode_unused_fields_and_long(command):
    with pytest.raises(p.UnsafeCommandError):
        p.encode(command)


def test_longest_color_preview_still_fits():
    command = p.light_preview(p.color_params(359, 100, 8))
    assert len(command) <= p.MAX_COMMAND_LENGTH


def test_parse_switch():
    assert p.parse_switch(b"#1") is True
    assert p.parse_switch(b"#0\r") is False
    with pytest.raises(p.ProtocolError):
        p.parse_switch(STATUS)


@pytest.mark.parametrize(
    ("parser", "reply"),
    [
        (p.parse_light, b"#0"),  # an ack is not a light reply
        (p.parse_light, b"#A1B2C3G9L80"),  # no checksum
        (p.parse_light, b"#A1x,2B2Z0"),
        (p.parse_mode_info, b"#0"),
        (p.parse_zone_info, b"#A360B101C101G\xff,\xf8L1\r"),  # brightness range < 1
        (p.parse_status, b"#I1.2.3O1L1B1V1R1S\x80\x80\x80\x80\x80W\x00\x00\r"),
        (p.parse_status, b"#0"),
    ],
)
def test_malformed_replies_raise_protocol_error(parser, reply):
    with pytest.raises(p.ProtocolError):
        parser(reply)


def test_non_ascii_info_reply_raises_protocol_error():
    with pytest.raises(p.ProtocolError):
        p.parse_device_info(b"#\xffGX\r", P2)


@pytest.mark.parametrize("field", [b"R" + b"9" * 400, b"I" + b"9" * 400])
def test_oversized_status_numbers_raise_protocol_error(field):
    reply = b"#" + field + b"O1L1B1S\x80\x80\x80\x80\x80W\x00\x00\r"
    with pytest.raises(p.ProtocolError):
        p.parse_status(reply)
