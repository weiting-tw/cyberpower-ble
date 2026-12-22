# Verification

How an agent exercises a change in this repo before it reaches review.
Human setup narrative lives in `README.md` (Install, Tests); this file
holds only what an agent needs.

## Starting the environment

There is nothing to start: this is a Home Assistant integration and a
background bridge. The gate is two test runs, from the repository root:

```sh
uv run --no-project --with pytest --with bleak python -m pytest -q
cd tests_ha && uv run --no-project --python 3.14 --with pytest-homeassistant-custom-component python bluetooth_requirements.py > .bluetooth-requirements.txt && uv run --no-project --python 3.14 --with pytest-homeassistant-custom-component --with-requirements .bluetooth-requirements.txt python -m pytest -q
```

The first runs the protocol and connection tests; the second runs the
integration inside a test Home Assistant (the newest release Python 3.14
gets) against a fake UPS. Neither touches Bluetooth or MQTT. CI runs the
same tests with pip in `.github/workflows/validate.yml`, the second on
Python 3.13 and 3.14.

<!-- drift:forge github -->
<!-- drift:entrypoint-cmd uv run --no-project --with pytest --with bleak python -m pytest -q -->
<!-- drift:entrypoint-cmd cd tests_ha && uv run --no-project --python 3.14 --with pytest-homeassistant-custom-component python bluetooth_requirements.py > .bluetooth-requirements.txt && uv run --no-project --python 3.14 --with pytest-homeassistant-custom-component --with-requirements .bluetooth-requirements.txt python -m pytest -q -->

It never prompts. A step needing a human aborts non-zero naming the
prerequisite — see Human prerequisites below.

**Proof it ran**: both commands exit zero and neither summary line reports
`skipped`. A skip in the first means bleak is missing and the connection
tests in `tests/test_device.py` did not run.

## Checks

There is no task runner; the commands are these.

| What | Command |
| --- | --- |
| The gate | the two commands above |
| One test module | `uv run --no-project --with pytest --with bleak python -m pytest -q tests/test_protocol.py` |
| hassfest and the HACS checks, which run only in CI | `gh run list --workflow Validate --limit 5`, then `gh run view <id> --log-failed` |

**A flaky test gets its cause fixed.** A sleep, a retry until green, or a
skip only hides it. Where the cause cannot be found, delete the test and say
why in the request, so the gap is on the record rather than in the suite.

## Human prerequisites

Run once, by a person. The start command fails until they are done.

- [ ] Install `uv`. It fetches Python 3.14 and the test dependencies by
      itself.
- [ ] Only for a check against a real UPS: a CyberPower UPS with Bluetooth
      in range of the machine, nothing else connected to it (the phone app
      or a running bridge), and the developer's go-ahead for that run.

Review settings on GitHub, for when a second maintainer joins. None is set
today: with one maintainer, branch protection would only block the
maintainer's own pushes to `main`. These are a repo admin's to change; an
agent changes none of them.

- [ ] `CODEOWNERS` lists the always-human paths, and the default branch
      requires code-owner review.
- [ ] New commits dismiss earlier approvals.
- [ ] No bot account is a required approver.
- [ ] Unresolved review threads block the merge.

Approving low-risk changes automatically is the `claude-approvals` skill's
job, where it is installed.

## Ports

Not applicable. cyberpower-ble has no listening service, so several agents
can run the gate in the same clone at once.

## Changes that need a real UPS

These cannot be verified with the tests alone. Open the request as a
draft, then verify against a real unit:

- `custom_components/cyberpower_ble/protocol.py` and `device.py`, where a
  change alters the bytes written or how a reply is read: the tests replay
  replies in one model's format (the GX150C2M), so a new command or reply field needs
  a unit to answer it.
- `bridge/cyberpower_mqtt_bridge.py`, for discovery or topics as Home
  Assistant sees them: the tests do not run an MQTT broker.

Evidence cites the commit SHA and the UPS model and firmware, never its
serial number or Bluetooth address (see `issue-tracker.md`).

Agent may send commands to a real UPS: **no**, unless the developer says
yes for that run, and then only commands the allowlist already accepts,
reads before writes. The bridge's MQTT login lives in the developer's own
config file outside this repo; check that it is present, never print it.

## Capturing evidence

- Recording: none. This is a library and a background service; evidence is
  test output, plus, for a change that writes to a UPS, the state read back
  from it afterwards.
- Screenshots: only for a change to the config flow or to entity names, of
  a Home Assistant frontend, with Playwright.
- UI locale: **`en`**. The integration ships `en` and `zh-Hant`
  translations. Home Assistant picks the language from
  the user profile's Language setting; that setting overrides the browser's language.
  Browser automation defaults to `en-US`, so set it on every capture:
  `"locale"` in a `record-walkthrough` scenario, `locale` on the
  Playwright browser context for screenshots. Captions and narration
  follow the language requests are written in (`"captionLocale"`).

<!-- A UI with one language keeps the UI locale line as "UI locale: not
     applicable, the UI has one language" and drops the rest of it. -->

**This document is where the capture rules live**, and the request
document points here rather than restating them. A capture taken on the
developer's own machine carries their account's data, username, and home
paths as readily as a shared environment does. Assert on the frame, a
marker, or fixture data, and crop or mask what the tool happened to be
showing.

For a change behind a mode switch or feature flag, confirm the far end
received the call. A healthy container and a green build are not
evidence that an integration is wired up.

## Not verified

- The integration on a real Home Assistant with a real Bluetooth adapter or
  ESPHome proxy: so far it has run only in the test Home Assistant and
  through the bridge, which shares `protocol.py` and `device.py`.
- The on-battery flag (status bit 1, "utility failure"): it needs the UPS
  unplugged from the wall, which only the developer does.
- The 8-colour preview (about 87 bytes) over BlueZ older than 5.62 or an
  ESPHome proxy, where the write size is unknown or smaller.
- Models other than the GX150C2M.

A gap you could have closed is not a gap. Run the check whose dependency
you have already seen running, and report a check you skipped as untried,
rather than recording it here as one this repo cannot run.

