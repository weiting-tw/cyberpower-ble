# Context

The project's vocabulary: the words **we** use consistently in code, comments
and docs. Command names and reply fields keep the UPS's own spelling.

## UPS

A CyberPower UPS with Bluetooth LE, the kind the PowerPanel phone app talks
to. "The device" always means the UPS.

## Output vs. utility power

**Output** is the power the UPS delivers to its own outlets. **Utility power**
(mains) is the wall power coming in. "On battery" means utility power is gone
and the UPS is running its output from the battery.

Nothing in this project switches the output. The UPS accepts commands that do,
and `protocol.py` refuses to build them.

## Light / LEDs

The LED light bar on models that have one (bit 46 of the P9 feature bitmap).
In Home Assistant it is the `light` entity. Turning that light off sends
`M1:0`, which switches the **LEDs** off; it is never the output.

LED power (`M1`, on/off) and **brightness** (a level from 0 to the zone's
maximum, 80 on the GX150C2M) are separate settings.

## Mode (effect)

How the LEDs animate. Numbered the way the UPS numbers them, 1-10: Zen,
Chasing Unicorns, Disco, Flow, Respawn, Slow Roll, Shuffle, Cylon Eye, Solid,
Pulse. 0 means "LEDs off" and is not a mode we offer; `M1` handles off.

In Home Assistant this is called **effect**, HA's existing word for it, and
`effect_list` holds only the modes the zone reports as supported.

## Zone

A group of LEDs addressed together. Every command here addresses zone 0. `L4`
describes a zone: its brightness range and which modes it supports.

## Mode info

What one mode lets you change, from `L5`: how many **speed levels** it has
(the effect speed runs 0 to levels - 1), how many **colors** it takes (0 means
it ignores color), and whether it has a direction.

## Preview vs. save (M2 / M3)

`M2` **previews** a light setting: the LEDs change at once, but the UPS goes
back to its saved setting by itself about 60 seconds after the last `M2`.
`M3:1` **saves** what was previewed; `M3:0` **discards** it.

Every change from Home Assistant is one or more `M2` previews followed by one
`M3:1`. If a preview is rejected, `M3:0` follows so the UPS does not sit on a
half-applied setting until its own timeout.

## Status flags

The `S` field of the `D` status reply: 40 bits in 5 raw bytes. The top bit of
every byte is always set and means nothing. The bits used here are utility
failure (on battery), battery critical, charging, overload and output off; see
the `FLAG_*` constants in `protocol.py` for their positions.

The utility-failure bit's position comes from the PowerPanel app's event
table. It has **not yet been observed during a real outage**.

## Rating

The UPS's rated VA and watts, from `P2`. Output power in watts is derived as
load (a whole percent of the rated watts) × rated watts / 100.

## Ack

`#0`: the reply to a write the UPS accepted. Anything else is a rejection.
