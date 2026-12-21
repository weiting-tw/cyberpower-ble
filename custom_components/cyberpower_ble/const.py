"""Shared constants."""

DOMAIN = "cyberpower_ble"

# Read the status every 5 seconds over a connection that stays open: a mains
# outage has to show up within seconds, and reconnecting for every read would
# take longer than the read itself.
UPDATE_INTERVAL = 5

# The light changes only when someone changes it, so it is read on every 6th
# status read (about every 30 s) to catch changes made elsewhere, plus right
# after every write from Home Assistant.
LIGHT_EVERY = 6
