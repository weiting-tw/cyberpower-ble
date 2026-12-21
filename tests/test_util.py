"""Brightness mapping between Home Assistant (1..255) and the UPS (0..max)."""

import pytest

from conftest import util

MAX = 80  # brightness_max reported by the GX150C2M (L4 "L81")


def test_full_scale_maps_both_ways():
    assert util.ups_to_ha_brightness(MAX, MAX) == 255
    assert util.ha_to_ups_brightness(255, MAX) == MAX


def test_lowest_ha_brightness_never_turns_the_leds_dark():
    assert util.ha_to_ups_brightness(1, MAX) == 1


def test_dark_ups_level_still_reports_a_valid_ha_brightness():
    assert util.ups_to_ha_brightness(0, MAX) == 1


@pytest.mark.parametrize("level", range(1, MAX + 1))
def test_every_ups_level_survives_a_round_trip(level):
    ha = util.ups_to_ha_brightness(level, MAX)
    assert 1 <= ha <= 255
    assert util.ha_to_ups_brightness(ha, MAX) == level


def test_out_of_range_values_are_clamped():
    assert util.ups_to_ha_brightness(MAX + 5, MAX) == 255
    assert util.ups_to_ha_brightness(-3, MAX) == 1
    assert util.ha_to_ups_brightness(300, MAX) == MAX
