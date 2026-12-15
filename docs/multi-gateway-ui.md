# Multi-gateway: Flet screen and the bridge contract it needs

Status: the screen is written and unit-tested on this PC. It is **not** yet fed by the bridge.
Until the bridge serves `/api/multi_gateway/state`, the screen shows a notice and nothing else.
Nothing here has run on hardware.

## 1. Files

| File | Role |
|---|---|
| `src/multi_gateway_ui.py` | Pure logic for display: form parsing, bridge data → inputs, alert and result text. No `flet`. |
| `src/views/multi_gateway.py` | The screen (`multi_gateway_view`). Reads through `data.py` only. |
| `src/live.py` | `multi_gateway_state()` (GET) and `save_multi_gateway_settings()` (POST). |
| `src/data.py` | Re-exports the two functions above (views never import `live` directly). |
| `src/main.py` | Registers the view as `multi_gateway`. |
| `src/views/gateways.py` | "چند گیت‌وی" button next to "گیت‌وی جدید". |
| `tests/test_multi_gateway_ui.py` | Unit tests (14). |
| `tests/test_multi_gateway_view.py` | Screen smoke tests with a fake app (3). |

Logic is not repeated in the UI: rounding, weighting, quality, hysteresis and the round
summary all come from `src/multi_gateway.py`.

## 2. Bridge endpoints the screen expects (not yet implemented)

### GET `/api/multi_gateway/state`

Response (`ok` must be `true`; anything else means "not available"):

```json
{
  "ok": true,
  "now_s": 1234.5,
  "settings": {"rssi_period_s": 10, "max_conn": 10, "move_alert_count": 3, "effective_max_conn": 3},
  "gateways": [{"gw": "gw-a", "x": 0.28, "y": 0.25}],
  "bands": ["aa:bb:cc:dd:ee:01"],
  "samples": [{"gw": "gw-a", "mac": "aa:bb:cc:dd:ee:01", "rssi": -60, "t_s": 1234.0}],
  "last_known": {"aa:bb:cc:dd:ee:01": {"x": 0.5, "y": 0.5, "at_s": 1200.0}},
  "round": {"round": 7, "closed": true, "timed_out": false, "missing_gateways": [],
            "outcome_counts": {"ok": 5}, "bands": {"aa:bb:cc:dd:ee:01": "ok"}},
  "unassigned": {"aa:bb:cc:dd:ee:02": "not_seen"},
  "move_alerts": ["aa:bb:cc:dd:ee:03"],
  "gas_detected": false
}
```

- `round` is the `RoundCollector.summary` output, or `null` before the first round.
- `move_alerts` is what `MoveCounter.record` returned (bands that just reached the threshold).
- `samples` is the RSSI window the screen feeds into `SampleBook`. Its window is
  `max(30, 2 × rssi_period_s)` seconds (choice of the screen; the bridge only sends samples).
- `last_known` is used only when a band has no sample in the window (quality `stale`).

### POST `/api/multi_gateway/settings`

Body: `{"rssi_period_s": 10, "max_conn": 10, "move_alert_count": 3}` with the usual signed
actor header (the screen sends `admin_email` as the actor).

- The screen clamps before sending: period 1–600 s, move threshold 1–20, connections ≥ 1 and ≤ the
  build cap (`DEFAULT_MAX_CONN`, currently 10).
- The bridge then sends `settings` to each gateway over MQTT, and the real effective value comes
  back from the gateway (`settings_applied`). The screen shows `effective_max_conn` when present.

## 3. Reasons the result table shows

`ok`, `connect_failed`, `measure_timeout`, `not_worn`, `policy_blocked`, `unknown`,
`connection_lost`, `band_busy_scheduled`, `not_seen`, `no_free_gateway`.
Unknown reasons are shown as the raw code, so new firmware reasons do not crash the screen.

## 4. Alerts shown (separate from the log)

- **Gas** (`gas_detected`): first, always.
- **Not seen** (`unassigned` = `not_seen`).
- **Not worn** and **connect failed** (`round.bands`).
- **Moved too often** (`move_alerts`).

## 5. Known gaps

- The screen draws the map from the factory image, but only with the bridge state above. No
  live data is verified yet.
- `position_estimate` also returns quality `none` (no sighting and no last-known position). The
  screen shows it as "بدون موقعیت". This value is not listed in `docs/multi-gateway-api.md`.
- Only the Python side is tested. The screen has not been run on a real display.
