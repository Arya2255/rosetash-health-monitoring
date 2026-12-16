# Multi-gateway: API for the Flet UI

Status: backend and firmware parts are in `feature/multi-gateway`. Nothing here is wired to the
pages or to the bridge yet, and nothing has run on hardware.

## 1. Python API (`src/multi_gateway.py`, pure, no UI)

| Name | Use in the UI |
|---|---|
| `clamp_rssi_period(seconds)` | Value for the RSSI period setting. Default 10, minimum 1, raises `ValueError` below 1. |
| `clamp_max_conn(requested, build_cap)` | Value for the per-gateway connection cap. Default 9; clamped to the build cap (9 in fw 0.6.6-multi-gateway). |
| `MOVE_ALERT_COUNT`, `HYSTERESIS_DB`, `HYSTERESIS_ROUNDS` | Defaults for the move-alert threshold (3), hysteresis (6 dB, 3 rounds). |
| `MoveCounter(threshold)` | `record(macs)` returns bands that just reached the alert threshold (once each). |
| `SampleBook(window_s)` | `add(gw, mac, rssi, t_s)`, `median(gw, mac, now)`, `gateways_seeing(mac, now)`. |
| `Assigner(cap, ...)` | `assign(macs, medians, busy_gateways)` returns `Assignment(by_band, unassigned, moves)`. |
| `plan_round(medians, gateways, cap)` | Per-gateway band lists for one round. |
| `assign_payload(round_no, macs, valid_s)` | Body for `roztash/<gw>/assign`. Raises `ValueError` on bad input. |
| `RoundCollector(round_no, gateways, started_s, deadline_s)` | `record(round, gw, {mac: outcome}, now)`, `closed(now)`, `summary(now)`. |
| `position_estimate(sightings, last_known, last_known_at_s)` | Map point. `quality` is `ok`, `low` (one gateway) or `stale` (none seen, last known). |
| `weight(rssi)` | `10^(rssi/10)`. |

Round summary (`RoundCollector.summary`):

```json
{"round": 7, "closed": true, "timed_out": false, "missing_gateways": [],
 "outcome_counts": {"ok": 5, "connect_failed": 1}, "bands": {"aa:bb:...": "ok"}}
```

## 2. MQTT topics (per gateway, `roztash/<gw>/...`)

| Topic | Direction | Body | Notes |
|---|---|---|---|
| `settings` | app → gateway | `{"rssi_period_s":10,"max_conn":9}` | Gateway replies with `settings_applied` (effective `max_conn` is in the detail) or `settings_error`. |
| `assign` | app → gateway | `{"v":1,"round":N,"valid_s":S,"macs":[...]}` | Not retained. Gateway replies `assign_applied` or `assign_error`. Expired or missing assignment means the full list. |
| `presence` | gateway → app | `bands`, `samples` (`mac`, `rssi`, `age_ms`), `dropped` | Samples are sent once per RSSI period. |
| `health` | gateway → app | `fail`, `reason` | `reason` is one of `connect_failed`, `measure_timeout`, `not_worn`, `policy_blocked`, `unknown`. |
| `status` | gateway → app | `gas_detected`, temperature, humidity | Gas changes are sent at once. |
| `event` | gateway → app | `type`, `mac`, `detail` | Includes `assign_applied`, `settings_applied`, and errors. |

## 3. Alerts the UI should show

- **Not seen:** `unassigned` with reason `not_seen` (from `Assignment`) or `measure_unavailable` event.
- **Not worn:** `reason = not_worn` in health.
- **Connect failed:** `reason = connect_failed`.
- **Moved too often:** a band returned by `MoveCounter.record`.
- **Gas:** `gas_detected` in status (immediate).

Gas and temperature alerts are not part of the measurement round.

## 4. Bridge (`backend/bridge.py`, `backend/multi_gateway_rounds.py`)

- **Settings** go to each gateway on `roztash/<gw>/settings` as `{"rssi_period_s", "max_conn"}` (sent on change, and again every 60 s). Move threshold and alert count stay in the app.
- **Samples:** `presence.samples` feed the RSSI sample book (window = max(30 s, 3 × RSSI period)).
- **Rounds:** one round runs back to back. Deadline = `health_interval_s` (the health window). Each gateway gets `roztash/<gw>/assign` with `valid_s = min(health_interval_s, 600)`. Gateways with no bands get an empty list.
- **Outcomes:** a band's `health` result counts only if the band was assigned to that gateway and the message is not a manual one (`request_id`). Gateways that sent nothing by the deadline are listed as `silent_gateways`; assigned bands without a result are `unknown`.
- **Round closes only at the deadline.** The firmware does not yet send a per-round "done" event, so the round cannot close early.
- **HTTP:** `GET /api/multi-gateway/settings` returns `settings`, `effective` (cap after the build limit), `round_deadline_s`, `round`, `now_s` (server clock, seconds), `samples` (current window: `{gw, mac, rssi, t_s}`, same clock as `now_s`) and `last` (last round summary, including `assignment`: `{gw: [mac, ...]}`, and `unassigned`). `POST` the same path with the four settings and `actor` (needs the same role as monitoring settings). Errors return 400, or 403 for `forbidden`.

## 5. Not yet connected

- No page uses these functions yet.
- Build cap is 9 (fw 0.6.6-multi-gateway). Nine is the ceiling of this ESP32-S3 core: the NimBLE Kconfig range and the controller both stop at 9, so a build asking for 10 is invalid and silently falls back to 3. Libraries are rebuilt from ESP-IDF v5.5.5 with `CONFIG_BT_NIMBLE_MAX_CONNECTIONS=9`, `CONFIG_BT_CTRL_BLE_MAX_ACT=10` and `CONFIG_BT_NIMBLE_HOST_ALLOW_CONNECT_WITH_SCAN=y`.
- Firmware cannot measure several bands at once (one job at a time). `assign` only narrows which bands run, one after another.
- Two scheduled lanes (fw 0.6.5): `ble` (scan, commands, diagnostics) and `ble_slot` (health jobs only). Connects are serialized by the shared connect gate. Round dispatch rules are in `firmware/gateway/lane_dispatch.h` (host tested).
- Scanning during a connect attempt is on (fw 0.6.6): with `CONFIG_BT_NIMBLE_HOST_ALLOW_CONNECT_WITH_SCAN` the host no longer returns `BLE_HS_EBUSY`, so the passive scan keeps running and RSSI/presence do not stall. If a board's controller still refuses, the firmware stops the scan once, retries once, and logs `connect_scan_fallback`. `conn_slots.h` (host tested) is still not wired into the firmware.
