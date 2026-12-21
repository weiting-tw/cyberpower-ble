"""Pure helpers with no Home Assistant imports.

Kept separate so the tests can run without Home Assistant installed. The file
is loaded by path in the tests, so it must not use relative imports either.
"""

from __future__ import annotations


def ups_to_ha_brightness(level: int, brightness_max: int) -> int:
    """UPS brightness level 0..brightness_max -> Home Assistant 1..255.

    Never returns 0: Home Assistant reads brightness 0 as "off", but the LEDs
    are switched by M1, not by brightness, so a lit light must report at least 1.
    """
    level = max(0, min(brightness_max, level))
    return max(1, round(level * 255 / brightness_max))


def ha_to_ups_brightness(brightness: int, brightness_max: int) -> int:
    """Home Assistant 1..255 -> UPS brightness level 1..brightness_max.

    HA's lowest brightness, 1, would round to level 0 and look like the LEDs
    went dark while HA still shows them on, so the floor is level 1.
    """
    return max(1, min(brightness_max, round(brightness * brightness_max / 255)))
