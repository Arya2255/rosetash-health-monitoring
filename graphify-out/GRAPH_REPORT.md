# Graph Report - rosetash-health-monitoring  (2026-12-09)

## Corpus Check
- 194 files · ~187,162 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 67 file(s) not represented in the graph (top: .ino 18, .log 12, .ttf 10)

## Summary
- 3186 nodes · 7584 edges · 142 communities (94 shown, 48 thin omitted)
- Extraction: 91% EXTRACTED · 9% INFERRED · 0% AMBIGUOUS · INFERRED: 679 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `575b8c5d`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- sys
- flet
- BleCentral
- Arduino.h
- LoginUiTests
- provisioner.py
- provisioning.py
- MqttLink
- bridge.py
- discovery.cpp
- .allows
- json
- src/live.py
- with
- txt
- DiagnosticCommand
- time
- features_probe.py
- ManualMeasureCommand
- VibrationCommand
- tempfile
- settings_view
- hashlib
- map.py
- data.py
- open_band_form
- manifest.json
- employees_view
- db
- remote.py
- ble_central.cpp
- test_employees_ui.py
- .workerLoop
- views/live.py
- applog.py
- bridge_auth.py
- log
- fa_num
- portable_runtime.py
- test_gateway_discovery.py
- band_battery.py
- steps
- test_gateways_ui.py
- .employee
- steps
- gateways_view
- employee_schedule.py
- main
- info
- band_distance.py
- admin_roles.py
- discover_gateways
- diagnostics.py
- App
- open_employee_form
- IsolatedBridge
- backend/battery_alerts.py
- math
- operational_alerts.py
- BrokerDiscoveryRetry
- test_bands_ui.py
- test_definitions_ui.py
- ble_policy_host_test.cpp
- DiagnosticUITests
- NimBLEScan
- pubspec.yaml
- mock_data.py
- bands_view
- DeliveryTests
- DiscoveryServer
- MqttPacketGuard
- BatteryAlertTests
- _host_ip_candidates
- ingest
- main
- OperationalAlertTests
- NimBLEClient
- NimBLEAddress
- .value
- backend/gateway_diagnostics.py
- Vitals
- ProfileNavigationTests
- upsert_gateway
- test_multidev_ui.py
- NimBLERemoteCharacteristic
- FakeApp
- text
- exception
- GatewayDiagnosticTests
- FakePage
- test_map_live.py
- MonitoringPolicyTests
- BundleLayoutTests
- NimBLEDevice.h
- NimBLEDevice
- _line_row
- BridgeUtf8HttpTests
- FrozenBundleTests
- PayloadValidationTests
- ManualMeasurementTests
- test_logs_ui.py
- ClientTests
- DiscoveryClient
- test_applog.py
- OperationalHTTPTests
- TestEmailOtp
- TestEmailOtp
- _GatewayUiPage
- ManualMeasurementTests
- Sighting
- FakeQueue
- person
- _Handler
- BleAuthorizationTests
- BleDiscoveryTests
- Cp1252Console
- Stage
- _ensure
- AlertContactUiTests
- texts
- BridgeAuthTests
- _MemoryConnection
- PortableBridgeTests
- PortableRuntimeTests
- RemoteWebStatusTests
- start_demo.sh
- LoopbackIntegration
- app_version
- LiveAlertStateTests
- test_sidebar.py
- OtpConsoleDebugTests
- WebEntrypointTests
- run_host_test.sh
- run_policy_tests.sh
- monitor_eth.sh
- texts
- rosetash-health-monitoring

## God Nodes (most connected - your core abstractions)
1. `BleCentral` - 147 edges
2. `txt()` - 125 edges
3. `fa_num()` - 80 edges
4. `MqttLink` - 62 edges
5. `millis()` - 42 edges
6. `db()` - 37 edges
7. `card()` - 37 edges
8. `employees_view()` - 34 edges
9. `_live_detail()` - 33 edges
10. `gateways_view()` - 33 edges

## Surprising Connections (you probably didn't know these)
- `request()` --calls--> `sign_request()`  [INFERRED]
  tests/test_ble_discovery.py → src/bridge_auth.py
- `_schedule_window_start()` --calls--> `normalize_schedule()`  [INFERRED]
  backend/bridge.py → src/employee_schedule.py
- `_monitoring_state()` --calls--> `is_scheduled()`  [INFERRED]
  backend/bridge.py → src/employee_schedule.py
- `_monitoring_state()` --calls--> `normalize_schedule()`  [INFERRED]
  backend/bridge.py → src/employee_schedule.py
- `employee_scan_policy()` --calls--> `active_employee_macs()`  [INFERRED]
  backend/bridge.py → src/employee_schedule.py

## Import Cycles
- None detected.

## Communities (142 total, 48 thin omitted)

### Community 0 - "sys"
Cohesion: 0.05
Nodes (3): send_otp_email(), _send_email_otp(), NoDefaultOperationalDataTests

### Community 1 - "flet"
Cohesion: 0.06
Nodes (42): att_chip(), avatar_circle(), back_button(), kv_row(), mini_caption(), person_avatar(), pill(), stat_card() (+34 more)

### Community 2 - "BleCentral"
Cohesion: 0.02
Nodes (72): BleCentral, adv_count_, cancelled_, clients_, connecting_, control_ready_, counter_, diagnostic_probe_mode_ (+64 more)

### Community 3 - "Arduino.h"
Cohesion: 0.05
Nodes (32): configLoad(), copyStr(), validGatewayId(), diagnosticRequestId(), parseDiagnosticCommand(), buildGatewayDiscoveryReply(), GatewayDiscoveryInfo, fw (+24 more)

### Community 4 - "LoginUiTests"
Cohesion: 0.06
Nodes (27): ensure_has_role(), _login_countdown_is_active(), login_view(), _countdown_is_active(), _login_view_is_active(), _on_back(), _on_request_otp(), check_and_send() (+19 more)

### Community 5 - "provisioner.py"
Cohesion: 0.05
Nodes (31): alert_recipients(), _group(), hse_contacts(), _match_score(), _norm(), resolve_alert_contact(), _scope(), _valid() (+23 more)

### Community 6 - "provisioning.py"
Cohesion: 0.07
Nodes (33): section_header(), validate_gw_id(), _bundle_card(), _chip(), _field(), _help_card(), _identity_compatible(), _identity_warnings() (+25 more)

### Community 7 - "MqttLink"
Cohesion: 0.08
Nodes (19): failName(), MqttLink, base_, ble_, buffer_ready_, cfg_, diagnostics_, incoming_policy_ (+11 more)

### Community 8 - "bridge.py"
Cohesion: 0.08
Nodes (29): _band_location(), _bands_known_view(), _decode_spo2(), dispatch_alert_notifications(), dispatch_battery_alerts(), employee_scan_policy(), _employee_status(), _employee_vitals() (+21 more)

### Community 9 - "discovery.cpp"
Cohesion: 0.05
Nodes (27): DiscoveryClient, PollResult, Failure, Idle, Pending, Success, started_ms_, udp_ (+19 more)

### Community 10 - ".allows"
Cohesion: 0.09
Nodes (26): HealthSchedule, count_, cursor_, enabled_, interval_ms_, snapshot_, started_ms_, manualMeasureAllowed() (+18 more)

### Community 11 - "json"
Cohesion: 0.06
Nodes (19): _adapter_candidates(), _bridge_health(), _check_port(), _diagnose(), _get_ethernet_adapters(), _is_windows(), _log_file(), network_fix_view() (+11 more)

### Community 12 - "src/live.py"
Cohesion: 0.06
Nodes (27): error(), _log(), mask_mac(), warn(), sign_request(), acknowledge_alert(), delete_band(), delete_catalog() (+19 more)

### Community 13 - "with"
Cohesion: 0.04
Nodes (48): defaults, env, needs, runs-on, steps, timeout-minutes, run, PYTHONDONTWRITEBYTECODE (+40 more)

### Community 14 - "txt"
Cohesion: 0.08
Nodes (33): battery_alert_panel(), battery_delivery_text(), card(), _dialog(), open_gateway_delete(), _del(), _pop(), txt() (+25 more)

### Community 15 - "DiagnosticCommand"
Cohesion: 0.07
Nodes (34): DiagnosticAction, None, Probe, Scan, DiagnosticCommand, action, mac, received_ms (+26 more)

### Community 16 - "time"
Cohesion: 0.07
Nodes (18): _env(), internet_available(), last_check_age(), _probe(), _probe_tcp(), _probe_url(), fetch_snapshot(), find_phone_gateway() (+10 more)

### Community 17 - "features_probe.py"
Cohesion: 0.08
Nodes (28): build(), connect_with_retry(), crc16(), decode(), enumerate_services(), find(), log(), main() (+20 more)

### Community 18 - "ManualMeasureCommand"
Cohesion: 0.06
Nodes (30): ManualMeasureCommand, mac, received_ms, request_id, ttl_ms, vitals, ManualMeasureOffer, Accepted (+22 more)

### Community 19 - "VibrationCommand"
Cohesion: 0.08
Nodes (34): CommandOffer, Accepted, Busy, Completed, Conflict, Duplicate, CommandTake, Expired (+26 more)

### Community 20 - "tempfile"
Cohesion: 0.09
Nodes (18): download(), main(), main(), main(), MigrationTests, main(), touch(), arduino_cli() (+10 more)

### Community 21 - "settings_view"
Cohesion: 0.08
Nodes (11): settings_view(), _add_admin(), _net_rm(), _open_add_dialog(), _remove_admin_click(), _sync_allowed_emails(), AdminProfileTests, walk() (+3 more)

### Community 22 - "hashlib"
Cohesion: 0.10
Nodes (15): main(), _cleanup_temp(), main(), main(), payload_files(), require(), validate_exe(), validate_payload() (+7 more)

### Community 23 - "map.py"
Cohesion: 0.08
Nodes (26): _approx_m(), _device_row(), _display_size(), _entry_marker(), _gw_marker(), _gw_name(), _gw_row(), _label_chip() (+18 more)

### Community 24 - "data.py"
Cohesion: 0.05
Nodes (18): can_backup(), can_edit_map(), can_manage_employee_schedules(), can_manage_remote(), can_view_logs(), can_view_settings(), list_admins(), live_available() (+10 more)

### Community 25 - "open_band_form"
Cohesion: 0.09
Nodes (17): can_manage_admins(), open_band_form(), _close_scan(), _err(), _save(), _scan_current(), _search_ble(), run_scan() (+9 more)

### Community 26 - "manifest.json"
Cohesion: 0.05
Nodes (39): built_at, core, sha256, size, flash, baud, chip, files (+31 more)

### Community 27 - "employees_view"
Cohesion: 0.12
Nodes (33): rel_age(), rssi_quality(), status_chip(), open_delete_confirm(), monitoring_admin(), monitoring_reason_text(), _live_detail(), _apply() (+25 more)

### Community 28 - "db"
Cohesion: 0.08
Nodes (18): acknowledge_live_alert(), bands_list(), catalogs_list(), db(), discover_bands_for_admin(), discover_network_gateways(), employees_list(), gateways_registry_list() (+10 more)

### Community 29 - "remote.py"
Cohesion: 0.12
Nodes (23): autostart(), _bin_name(), _bin_path(), bin_ready(), ensure_binary(), _env(), _exe(), _home() (+15 more)

### Community 30 - "ble_central.cpp"
Cohesion: 0.18
Nodes (13): scan_and_job_policy(), diagnostic_and_employee_sightings_stay_separate_on_revocation(), diagnostic_entry(), diagnostic_probe_battery_is_optional_and_validated(), diagnostic_probe_connects_and_reads_only_standard_battery(), diagnostic_probe_reports_connect_failure_and_rejects_stale_targets(), diagnostic_scan_is_bounded_and_policy_independent(), diagnostic_scan_needs_its_bounded_control_task() (+5 more)

### Community 31 - "test_employees_ui.py"
Cohesion: 0.07
Nodes (14): emp(), FakeApp, FakePage, fixture_urlopen(), FixturePhotoResponse, has_fixture_photo(), image_controls(), imgs() (+6 more)

### Community 32 - ".workerLoop"
Cohesion: 0.09
Nodes (15): JobState, Connecting, Done, Failed, Idle, Measuring, vTaskDelay(), QueueHandle_t (+7 more)

### Community 33 - "views/live.py"
Cohesion: 0.09
Nodes (21): _jalali_year_now(), monitoring_interval_card(), save(), clock_loop(), fa_clock(), fa_date(), gregorian_to_jalali(), _band_row() (+13 more)

### Community 34 - "applog.py"
Cohesion: 0.10
Nodes (15): close(), diagnostics_snapshot(), _disabled(), _env(), export_zip(), _is_backup(), log_dir(), _make_logger() (+7 more)

### Community 35 - "bridge_auth.py"
Cohesion: 0.09
Nodes (14): get_lock_url(), get_or_create_key(), lock(), unlock(), verify_key(), _key_path(), _load_key(), _message() (+6 more)

### Community 36 - "log"
Cohesion: 0.09
Nodes (16): command(), _delete_photos(), log(), main(), _photo_stem(), remove_band(), remove_catalog(), remove_employee() (+8 more)

### Community 37 - "fa_num"
Cohesion: 0.12
Nodes (22): emergency_banner(), _allowed(), gateway_diagnostics_card(), current(), run(), scan(), set_busy(), show() (+14 more)

### Community 38 - "portable_runtime.py"
Cohesion: 0.15
Nodes (16): start_tunnel_when_ready(), bridge_healthy(), configure_state(), hidden_process(), initialize(), LocalServices, port_open(), portable_enabled() (+8 more)

### Community 39 - "test_gateway_discovery.py"
Cohesion: 0.14
Nodes (8): _button(), _controls(), _controls_text(), _GatewayUiApp, GatewayUiDiscoveryTests, blocked_search(), MountedGatewayDiscoveryTests, _walk_text()

### Community 40 - "band_battery.py"
Cohesion: 0.12
Nodes (15): build_frame(), connect(), crc16(), encode_seq(), FrameAssembler, hexs(), log(), main() (+7 more)

### Community 41 - "steps"
Cohesion: 0.07
Nodes (26): runs-on, steps, GITHUB_TOKEN, jobs, build, name, on, push (+18 more)

### Community 42 - "test_gateways_ui.py"
Cohesion: 0.10
Nodes (12): suggest_gw_id(), _delta_xy(), handler(), _moved(), FakeApp, FakePage, find_gd(), main() (+4 more)

### Community 43 - ".employee"
Cohesion: 0.19
Nodes (3): LocationPolicyTests, local_ts(), MonitoringRuntimeTests

### Community 44 - "steps"
Cohesion: 0.08
Nodes (25): runs-on, steps, GITHUB_TOKEN, jobs, build, name, on, push (+17 more)

### Community 45 - "gateways_view"
Cohesion: 0.13
Nodes (19): open_gateway_form(), _clear(), _err(), _pos_text(), _save(), _confirm_network_define(), _confirm(), gateways_view() (+11 more)

### Community 46 - "employee_schedule.py"
Cohesion: 0.15
Nodes (9): active_employee_macs(), _as_tehran(), eligible_employee(), is_scheduled(), next_schedule_transition(), next_scheduled_start(), normalize_schedule(), _weekly_index() (+1 more)

### Community 47 - "main"
Cohesion: 0.14
Nodes (22): main(), make(), run_checks(), definitions_view(), _add(), _apply(), _cat_row(), _delete() (+14 more)

### Community 48 - "info"
Cohesion: 0.17
Nodes (18): info(), add_email(), allowed_emails(), _cf(), _cfg_path(), config(), ensure_config(), _find_app() (+10 more)

### Community 49 - "band_distance.py"
Cohesion: 0.14
Nodes (11): build_model_from_samples(), calibrate_mode(), fetch_snapshot(), find_bands(), format_distance(), format_rssi(), load_calibration(), main() (+3 more)

### Community 50 - "admin_roles.py"
Cohesion: 0.13
Nodes (7): _ensure_dir(), get_admin_name(), _read_roles(), remove_admin(), set_admin_name(), set_role(), _write_roles()

### Community 51 - "discover_gateways"
Cohesion: 0.17
Nodes (6): GatewayDiscoveryTests, reply(), reply(), _packet(), _broadcast_targets(), discover_gateways()

### Community 52 - "diagnostics.py"
Cohesion: 0.11
Nodes (7): collect_diagnostics(), _loopback_host(), _network_summary(), _package_version(), run_network_check(), DiagnosticsTests, socket_hostname()

### Community 53 - "App"
Cohesion: 0.16
Nodes (3): set_context(), App, _nav()

### Community 54 - "open_employee_form"
Cohesion: 0.13
Nodes (15): _cat_field(), _dialog(), _downscale(), _mime_of(), _del(), open_employee_form(), _err(), _on_pick_result() (+7 more)

### Community 55 - "IsolatedBridge"
Cohesion: 0.13
Nodes (5): EmployeeDeletionHTTPTests, EmployeeLifecycleTests, IsolatedBridge, MonitoringHTTPTests, PolicyPublishingTests

### Community 56 - "backend/battery_alerts.py"
Cohesion: 0.13
Nodes (10): claim(), ensure_schema(), _event(), observe(), record_publish(), record_result(), valid_percent(), add_recipients() (+2 more)

### Community 57 - "math"
Cohesion: 0.13
Nodes (8): distance_to_rssi(), KalmanFilter, monitor(), rssi_to_distance(), calculate_distance(), get_distance_quality(), main(), on_advertisement()

### Community 58 - "operational_alerts.py"
Cohesion: 0.17
Nodes (12): _gateway_records(), _health_records(), _insert_or_update(), _iso(), _location(), note_gateway_seen(), _positive_epoch(), _row_to_alert() (+4 more)

### Community 59 - "BrokerDiscoveryRetry"
Cohesion: 0.13
Nodes (12): BrokerDiscoveryRetry, force_due_, host_, kRetryMs, kRevalidateMs, last_attempt_ms_, last_success_ms_, network_ready_ (+4 more)

### Community 60 - "test_bands_ui.py"
Cohesion: 0.11
Nodes (7): band(), FakeApp, FakePage, labels_order(), live_doc(), norm(), texts_visible()

### Community 61 - "test_definitions_ui.py"
Cohesion: 0.11
Nodes (6): FakeApp, FakePage, labels_order(), norm(), opts_text(), texts_visible()

### Community 62 - "ble_policy_host_test.cpp"
Cohesion: 0.38
Nodes (14): accepted_ack_counts_even_if_the_link_has_disconnected(), ack_arriving_after_revocation_is_not_admitted(), invalid_frames_leave_the_current_write_pending(), main(), non_ack_reply_does_not_advance_the_pulse_train(), notify_ack(), policy(), prepare_vibration() (+6 more)

### Community 63 - "DiagnosticUITests"
Cohesion: 0.16
Nodes (7): App, DiagnosticUITests, request(), find_data(), Page, text(), walk()

### Community 64 - "NimBLEScan"
Cohesion: 0.12
Nodes (8): NimBLEScan, active, callback, max_results, scanning, starts, stops, NimBLEScanCallbacks

### Community 65 - "pubspec.yaml"
Cohesion: 0.11
Nodes (17): dependencies, flutter, description, environment, flutter, sdk, flutter, assets (+9 more)

### Community 66 - "mock_data.py"
Cohesion: 0.12
Nodes (7): attendance_summary(), _build_zone_log(), dept_summary(), _hm(), kpis(), _series(), zone_usage()

### Community 67 - "bands_view"
Cohesion: 0.19
Nodes (15): bands_view(), _apply(), _band_row(), _change_assignment(), _delete_band(), _edit_band(), _loop(), _refresh_now() (+7 more)

### Community 69 - "DiscoveryServer"
Cohesion: 0.20
Nodes (4): DiscoveryTests, DiscoveryServer, _is_local_host(), run_server()

### Community 70 - "MqttPacketGuard"
Cohesion: 0.15
Nodes (11): PolicyNetworkClient, guard, MqttPacketGuard, error_, header_bytes_, kBufferBytes, multiplier_, phase_ (+3 more)

### Community 72 - "_host_ip_candidates"
Cohesion: 0.13
Nodes (7): _child_process_options(), _current_wifi(), _host_ip_candidates(), netinfo(), _run_cmd(), _suggest_mqtt_host(), PortableResourcesTests

### Community 73 - "ingest"
Cohesion: 0.16
Nodes (9): ingest(), ensure_schema(), expire(), latest_by_mac(), matching_request(), record_health(), record_result(), accepts_result() (+1 more)

### Community 74 - "main"
Cohesion: 0.15
Nodes (10): session_path(), warning(), main(), _closed(), _do_logout(), _on_signal(), _save(), shot_tour() (+2 more)

### Community 76 - "NimBLEClient"
Cohesion: 0.13
Nodes (9): WarmClient, client, discovered, mac, NimBLEClient, connect_calls, connect_ok, connected (+1 more)

### Community 77 - "NimBLEAddress"
Cohesion: 0.15
Nodes (6): NimBLEAddress, mac_, NimBLEAdvertisedDevice, addr_, rssi_, rssi_reads

### Community 78 - ".value"
Cohesion: 0.26
Nodes (4): FakeApp, MonitoringUiTests, walk(), texts()

### Community 79 - "backend/gateway_diagnostics.py"
Cohesion: 0.23
Nodes (9): gateway_diagnostic(), create(), _devices(), expire(), publish_failed(), record_result(), _row(), status() (+1 more)

### Community 80 - "Vitals"
Cohesion: 0.14
Nodes (14): Vitals, battery, battery_ok, dev_fw, dev_hw, dev_maker, hrv, hrv_ack (+6 more)

### Community 81 - "ProfileNavigationTests"
Cohesion: 0.23
Nodes (5): active_labels(), Page, ProfileNavigationTests, texts(), walk()

### Community 82 - "upsert_gateway"
Cohesion: 0.18
Nodes (6): gateway_ids(), _norm_gw(), _pos_of(), remove_gateway(), upsert_gateway(), _valid_gw()

### Community 83 - "test_multidev_ui.py"
Cohesion: 0.20
Nodes (5): FakeApp, FakePage, iso(), make_doc(), norm()

### Community 84 - "NimBLERemoteCharacteristic"
Cohesion: 0.24
Nodes (6): NimBLERemoteCharacteristic, callback_, on_write, read_calls, read_value, subscribe_calls

### Community 86 - "text"
Cohesion: 0.33
Nodes (5): AlertsTests, DashboardTests, fake_app(), text(), walk()

### Community 87 - "exception"
Cohesion: 0.27
Nodes (7): exception(), instrument_ui(), _wrap(), _async_handler(), _handler(), _await_result(), ui_interaction()

### Community 90 - "test_map_live.py"
Cohesion: 0.22
Nodes (3): FakeApp, FakePage, walk()

### Community 93 - "NimBLEDevice.h"
Cohesion: 0.32
Nodes (3): NimBLERemoteService, ch_, NimBLEUUID

### Community 94 - "NimBLEDevice"
Cohesion: 0.25
Nodes (4): NimBLEDevice, client_idx, clients, scan

### Community 95 - "_line_row"
Cohesion: 0.29
Nodes (4): _norm_level(), tail(), _level_color(), _line_row()

### Community 100 - "test_logs_ui.py"
Cohesion: 0.25
Nodes (3): find_back(), find_button(), norm()

### Community 109 - "Sighting"
Cohesion: 0.33
Nodes (6): Sighting, addr, mac, rssi, seen_ms, used

### Community 110 - "FakeQueue"
Cohesion: 0.33
Nodes (4): FakeQueue, capacity, item_size, items

### Community 116 - "Stage"
Cohesion: 0.40
Nodes (5): Stage, Done, Hr, Hrv, Spo2

### Community 117 - "_ensure"
Cohesion: 0.50
Nodes (4): _ensure(), install_hooks(), _hook(), _thread_hook()

### Community 126 - "start_demo.sh"
Cohesion: 1.00
Nodes (3): check(), is_up(), start_demo.sh script

## Knowledge Gaps
- **252 isolated node(s):** `owner_`, `kMaxBands`, `kMaxSamples`, `kMaxClients`, `kMaxDiagnosticDevices` (+247 more)
  These have ≤1 connection - possible missing edges. (Counts symbols only; 1233 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **48 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BleCentral` connect `BleCentral` to `.workerLoop`, `NimBLEScan`, `Arduino.h`, `MqttLink`, `.allows`, `NimBLEClient`, `Sighting`, `Vitals`, `Stage`, `NimBLERemoteCharacteristic`, `ble_central.cpp`, `ble_policy_host_test.cpp`?**
  _High betweenness centrality (0.067) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `BleCentral` (e.g. with `diagnostic_probe_battery_is_optional_and_validated()` and `diagnostic_probe_connects_and_reads_only_standard_battery()`) actually correct?**
  _`BleCentral` has 3 INFERRED edges - model-reasoned connections that need verification._
- **What connects `owner_`, `kMaxBands`, `kMaxSamples` to the rest of the system?**
  _252 weakly-connected nodes found - possible missing edges._
- **Should `sys` be split into smaller, more focused modules?**
  _Cohesion score 0.05274725274725275 - nodes in this community are weakly interconnected._
- **Why does `txt()` connect `txt` to `sys`, `flet`, `views/live.py`, `bands_view`, `LoginUiTests`, `fa_num`, `provisioning.py`, `main`, `json`, `gateways_view`, `main`, `App`, `open_employee_form`, `map.py`, `settings_view`, `open_band_form`, `employees_view`, `_line_row`?**
  _High betweenness centrality (0.045) - this node is a cross-community bridge._
- **Should `flet` be split into smaller, more focused modules?**
  _Cohesion score 0.06059405940594059 - nodes in this community are weakly interconnected._
- **Why does `diagnostic_probe_connects_and_reads_only_standard_battery()` connect `ble_central.cpp` to `BleCentral`, `.allows`, `ble_policy_host_test.cpp`, `MqttLink`?**
  _High betweenness centrality (0.024) - this node is a cross-community bridge._