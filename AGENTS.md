# cyberpower-ble

This is a Home Assistant integration (installed through HACS) and a standalone
BLE-to-MQTT bridge that read a CyberPower UPS's status and drive its LED light
over Bluetooth LE, using a protocol worked out from the vendor's phone app.

The bridge imports `protocol.py` and `device.py` from
`custom_components/cyberpower_ble/`, so a change there ships in both.
Everything written to a UPS passes the command allowlist in `protocol.py`;
what may change there is in the Risk tier section of
`docs/agents/pull-request.md`.

Serial numbers and Bluetooth addresses of real units are personal data here:
tests and docs use `TEST00000000` and `AA:BB:CC:DD:EE:FF`.

## Pointers

- Domain vocabulary: `CONTEXT.md`
- Gold-standard tests: `tests/test_protocol.py` (replies captured from a
  GX150C2M), `tests_ha/test_device_path.py`
- When filing or triaging an issue, read `docs/agents/issue-tracker.md`
- When opening a pull request, read `docs/agents/pull-request.md`
- Before running or reporting verification, read `docs/agents/verification.md`

## Prevent Recurrence

- **Candidate**: Name who hits this again, in which file, on what change. No such scenario, nothing to propose.
- **Promote**: Offer the first tier that reaches them and only that one, pending confirmation — enforce it (assert/type/test) with its size quoted, else a comment at that site, else an agent-facing doc (`docs/agents/<topic>.md`, else `docs/agents/lessons-learned.md`) with one backtick-path line under Pointers and one sentence on why the tiers above cannot hold it.
- **Prune**: When adding to a file, audit the rest of it in the same pass. Drop entries once stale (obsolete version, now enforced, duplicated, or a transcript) — not by a fixed count.
