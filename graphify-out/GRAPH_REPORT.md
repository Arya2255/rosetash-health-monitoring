# Graph Report - manual-parallel  (2026-12-10)

## Corpus Check
- cluster-only mode — file stats not available

## Summary
- 3559 nodes · 8476 edges · 175 communities (119 shown, 56 thin omitted)
- Extraction: 91% EXTRACTED · 9% INFERRED · 0% AMBIGUOUS · INFERRED: 729 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `166bc49f`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- sys
- BleCentral
- LoginUiTests
- data.py
- MqttLink
- flet
- portable_runtime.py
- remote.py
- band_battery.py
- bridge.py
- settings_view
- ScanPolicy
- is_phone
- fa_num
- gateways_view
- Arduino.h
- DiagnosticCommand
- VibrationCommand
- with
- db
- employees_view
- ManualMeasureCommand
- map.py
- txt
- admin_roles.py
- manifest.json
- tempfile
- src/main.py
- ble_central.cpp
- hashlib
- json
- login.py
- diagnostic_probe_connects_without_any_battery_read
- open_employee_form
- applog.py
- App
- temp_measure_host_test.cpp
- .presence
- steps
- tagged
- argparse
- steps
- App
- employee_schedule.py
- backend/battery_alerts.py
- band_distance.py
- test_gateways_ui.py
- test_gateway_calibration.py
- ble_policy_host_test.cpp
- bands_view
- network_fix.py
- log
- provisioner.py
- discovery.cpp
- operational_alerts.py
- BrokerDiscoveryRetry
- os
- views/live.py
- test_bands_ui.py
- test_definitions_ui.py
- ingest
- error
- MqttPacketGuard
- build_provisioner_bundle.py
- time
- alert_contacts.py
- DeliveryTests
- DiagnosticUITests
- discover_network_gateways
- re
- discover_gateways
- NimBLEScan
- socket
- pubspec.yaml
- mock_data.py
- test_provisioning_ui.py
- gateway_temp_measure
- test_frozen_bundle.py
- main
- BatteryAlertTests
- upsert_gateway
- gateway_monitor.py
- GatewayDiscoveryTests
- OperationalAlertTests
- email_otp.py
- NimBLEClient
- Parsed
- NimBLEAddress
- ManualMeasurementTests
- Vitals
- .value
- ProfileNavigationTests
- backend/gateway_diagnostics.py
- netcheck.py
- test_multidev_ui.py
- band_scan_check.py
- protocol_host_test.cpp
- definitions_view
- EmployeeLifecycleTests
- features_probe.py
- band_rssi_monitor.py
- NimBLERemoteCharacteristic
- FakeApp
- main
- SpO2ManualTests
- exception
- DiagnosticsTests
- GasSensorTests
- GatewayDiagnosticTests
- FakePage
- test_map_live.py
- MonitoringPolicyTests
- LeaseTable
- gateway_discovery_protocol.h
- gateway_discovery_protocol_host_test.cpp
- BundleLayoutTests
- GasSirenTests
- upsert_employee
- queue.h
- GatewayDiscoveryResponder
- NimBLEDevice.h
- NimBLEDevice
- test_applog.py
- test_alert_routing.py
- OperationalHTTPTests
- BridgeUtf8HttpTests
- FrozenBundleTests
- PayloadValidationTests
- test_logs_ui.py
- test_map_zoom.py
- ClientTests
- replay_events.py
- test_band_distance.py
- battery_protocol_host_test.cpp
- run_app
- TestEmailOtp
- TestEmailOtp
- .test_health_check_rejects_non_object_json
- test_band_features.py
- test_band_rssi.py
- JobState
- FakeQueue
- redact_text
- _Handler
- BatteryReplyTests
- BleAuthorizationTests
- BleDiscoveryTests
- Cp1252Console
- PortableRuntimeTests
- Stage
- AlertContactUiTests
- BuildFrameTests
- texts
- BridgeAuthTests
- PortableBridgeTests
- RemoteWebStatusTests
- start_demo.sh
- LoopbackIntegration
- app_version
- build_littlefs
- progress_percent
- LiveAlertStateTests
- test_sidebar.py
- build_config
- WebEntrypointTests
- run_host_test.sh
- run_policy_tests.sh
- monitor_eth.sh
- texts
- rosetash-health-monitoring

## God Nodes (most connected - your core abstractions)
1. `BleCentral` - 150 edges
2. `txt()` - 127 edges
3. `fa_num()` - 82 edges
4. `MqttLink` - 81 edges
5. `millis()` - 43 edges
6. `db()` - 41 edges
7. `card()` - 39 edges
8. `gateways_view()` - 34 edges
9. `employees_view()` - 34 edges
10. `settings_view()` - 33 edges

## Surprising Connections (you probably didn't know these)
- `request()` --calls--> `sign_request()`  [INFERRED]
  tests/test_ble_discovery.py → src/bridge_auth.py
- `main()` --uses--> `LeaseTable`  [INFERRED]
  tests/test_band_lease.py → backend/band_lease.py
- `set_employee_monitoring()` --calls--> `can_manage_employee_schedules()`  [INFERRED]
  backend/bridge.py → src/admin_roles.py
- `set_employee_monitoring()` --calls--> `normalize_schedule()`  [INFERRED]
  backend/bridge.py → src/employee_schedule.py
- `request_measurement()` --calls--> `can_manage_employee_scanning()`  [INFERRED]
  backend/bridge.py → src/admin_roles.py

## Import Cycles
- None detected.

## Communities (175 total, 56 thin omitted)

### Community 1 - "BleCentral"
Cohesion: 0.03
Nodes (72): BleCentral, adv_count_, battery_at_, battery_step_, cancelled_, clients_, connecting_, control_ready_ (+64 more)

### Community 2 - "LoginUiTests"
Cohesion: 0.05
Nodes (30): _login_countdown_is_active(), login_view(), _countdown_is_active(), _login_view_is_active(), _on_back(), _on_request_otp(), check_and_send(), _on_resend() (+22 more)

### Community 3 - "data.py"
Cohesion: 0.05
Nodes (35): sign_request(), _on_click(), _run(), acknowledge_alert(), delete_band(), delete_catalog(), delete_employee(), delete_gateway() (+27 more)

### Community 4 - "MqttLink"
Cohesion: 0.06
Nodes (26): failName(), MqttLink, alarm_on_, alarm_pending_, alarm_want_on_, base_, ble_, buffer_ready_ (+18 more)

### Community 5 - "flet"
Cohesion: 0.07
Nodes (41): battery_alert_panel(), battery_delivery_text(), card(), section_header(), manual_alarm_card(), _relay_button(), validate_gw_id(), _action_btn() (+33 more)

### Community 6 - "portable_runtime.py"
Cohesion: 0.05
Nodes (30): start_tunnel_when_ready(), bridge_healthy(), configure_state(), hidden_process(), initialize(), LocalServices, port_open(), portable_enabled() (+22 more)

### Community 7 - "remote.py"
Cohesion: 0.09
Nodes (39): add_email(), allowed_emails(), autostart(), _bin_name(), _bin_path(), bin_ready(), _cf(), _cfg_path() (+31 more)

### Community 8 - "band_battery.py"
Cohesion: 0.06
Nodes (24): DiscoveryTests, battery_request(), build_frame(), checksum(), connect(), crc16(), crc8(), encode_seq() (+16 more)

### Community 9 - "bridge.py"
Cohesion: 0.08
Nodes (33): _band_location(), _bands_known_view(), dispatch_alert_notifications(), dispatch_battery_alerts(), employee_scan_policy(), _employee_status(), _employee_vitals(), _employees_view() (+25 more)

### Community 10 - "settings_view"
Cohesion: 0.06
Nodes (20): _bale_path(), bale_token_status(), _Blob, clear_bale_token(), _dpapi(), _read_saved_bale(), save_bale_token(), settings_view() (+12 more)

### Community 11 - "ScanPolicy"
Cohesion: 0.08
Nodes (30): HealthSchedule, count_, cursor_, enabled_, interval_ms_, snapshot_, started_ms_, manualMeasureAllowed() (+22 more)

### Community 12 - "is_phone"
Cohesion: 0.08
Nodes (34): _norm_level(), tail(), pill(), stat_card(), attendance_summary(), filter_row(), flow(), is_phone() (+26 more)

### Community 13 - "fa_num"
Cohesion: 0.06
Nodes (35): emergency_banner(), _allowed(), gateway_diagnostics_card(), current(), run(), scan(), set_busy(), show() (+27 more)

### Community 14 - "gateways_view"
Cohesion: 0.07
Nodes (20): gateways_view(), _define(), _discovery_is_current(), _draw_discovered(), define_from_network(), _new(), on_delete(), on_edit() (+12 more)

### Community 15 - "Arduino.h"
Cohesion: 0.06
Nodes (21): isAlarmAction(), parseAlarmCommand(), configLoad(), copyStr(), validGatewayId(), filterHrSamples(), isValidHrSample(), measureRequestId() (+13 more)

### Community 16 - "DiagnosticCommand"
Cohesion: 0.06
Nodes (36): DiagnosticAction, None, Probe, Scan, DiagnosticCommand, action, mac, received_ms (+28 more)

### Community 17 - "VibrationCommand"
Cohesion: 0.07
Nodes (36): CommandOffer, Accepted, Busy, Completed, Conflict, Duplicate, CommandTake, Expired (+28 more)

### Community 18 - "with"
Cohesion: 0.04
Nodes (48): defaults, env, needs, runs-on, steps, timeout-minutes, run, PYTHONDONTWRITEBYTECODE (+40 more)

### Community 19 - "db"
Cohesion: 0.07
Nodes (24): acknowledge_live_alert(), bands_list(), catalogs_list(), command(), db(), discover_bands_for_admin(), employees_list(), gateways_registry_list() (+16 more)

### Community 20 - "employees_view"
Cohesion: 0.10
Nodes (38): avatar_circle(), person_avatar(), rel_age(), rssi_quality(), status_chip(), employee_card(), _vital(), open_delete_confirm() (+30 more)

### Community 21 - "ManualMeasureCommand"
Cohesion: 0.06
Nodes (30): ManualMeasureCommand, mac, received_ms, request_id, ttl_ms, vitals, ManualMeasureOffer, Accepted (+22 more)

### Community 22 - "map.py"
Cohesion: 0.08
Nodes (27): _approx_m(), _device_row(), _display_size(), _entry_marker(), _gw_marker(), _gw_name(), _gw_row(), _label_chip() (+19 more)

### Community 23 - "txt"
Cohesion: 0.09
Nodes (21): main(), make(), run_checks(), latest_changes(), att_chip(), back_button(), kv_row(), mini_caption() (+13 more)

### Community 24 - "admin_roles.py"
Cohesion: 0.07
Nodes (22): can_backup(), can_delete_employees(), can_edit_map(), can_manage_employee_schedules(), can_manage_remote(), can_view_logs(), can_view_settings(), _ensure_dir() (+14 more)

### Community 25 - "manifest.json"
Cohesion: 0.05
Nodes (39): built_at, core, sha256, size, flash, baud, chip, files (+31 more)

### Community 26 - "tempfile"
Cohesion: 0.07
Nodes (10): main(), main(), main(), main(), main(), MigrationTests, main(), touch() (+2 more)

### Community 27 - "src/main.py"
Cohesion: 0.09
Nodes (17): dialog_w(), page_w(), clock_loop(), fa_clock(), fa_date(), gregorian_to_jalali(), _dialog(), open_band_delete() (+9 more)

### Community 28 - "ble_central.cpp"
Cohesion: 0.13
Nodes (7): BleCentral::ScanCb, owner_, millis(), vTaskDelay(), xSemaphoreCreateMutex(), xSemaphoreGive(), xSemaphoreTake()

### Community 29 - "hashlib"
Cohesion: 0.13
Nodes (14): main(), _cleanup_temp(), main(), main(), payload_files(), require(), validate_exe(), validate_payload() (+6 more)

### Community 30 - "json"
Cohesion: 0.10
Nodes (14): bale_targets(), _load_seen(), _message(), _notify(), notify_new_episodes(), notify_text(), _save_seen(), _log() (+6 more)

### Community 31 - "login.py"
Cohesion: 0.08
Nodes (16): get_lock_url(), get_or_create_key(), lock(), unlock(), verify_key(), ensure_has_role(), _key_path(), _load_key() (+8 more)

### Community 32 - "diagnostic_probe_connects_without_any_battery_read"
Cohesion: 0.16
Nodes (17): Sighting, addr, mac, rssi, seen_ms, used, diagnostic_and_employee_sightings_stay_separate_on_revocation(), diagnostic_entry() (+9 more)

### Community 33 - "open_employee_form"
Cohesion: 0.11
Nodes (19): _cat_field(), _dialog(), _downscale(), _jalali_year_now(), _mime_of(), _del(), open_employee_form(), _err() (+11 more)

### Community 34 - "applog.py"
Cohesion: 0.10
Nodes (15): close(), diagnostics_snapshot(), _disabled(), _env(), _error_summary(), export_zip(), _extra_sources(), _is_backup() (+7 more)

### Community 35 - "App"
Cohesion: 0.12
Nodes (8): App, BandScanUiTests, employee(), Page, PersonnelUITests, tagged(), text(), walk()

### Community 36 - "temp_measure_host_test.cpp"
Cohesion: 0.13
Nodes (17): parseTempMeasureCommand(), TempMeasureCommand, received_ms, request_id, ttl_ms, TempMeasureQueue, queued_, running_ (+9 more)

### Community 37 - ".presence"
Cohesion: 0.18
Nodes (4): LocationPolicyTests, local_ts(), MonitoringRuntimeTests, PolicyPublishingTests

### Community 38 - "steps"
Cohesion: 0.07
Nodes (26): runs-on, steps, GITHUB_TOKEN, jobs, build, name, on, push (+18 more)

### Community 39 - "tagged"
Cohesion: 0.15
Nodes (8): AlertsTests, DashboardTests, fake_app(), ManualMeasurementTests, tagged(), text(), walk(), SpO2ManualUiTests

### Community 40 - "argparse"
Cohesion: 0.16
Nodes (15): build(), crc16(), decode(), hexs(), main(), run(), on_notify(), ts() (+7 more)

### Community 41 - "steps"
Cohesion: 0.08
Nodes (25): runs-on, steps, GITHUB_TOKEN, jobs, build, name, on, push (+17 more)

### Community 42 - "App"
Cohesion: 0.14
Nodes (4): set_context(), active_navigation_view(), App, _nav()

### Community 43 - "employee_schedule.py"
Cohesion: 0.15
Nodes (9): active_employee_macs(), _as_tehran(), eligible_employee(), is_scheduled(), next_schedule_transition(), next_scheduled_start(), normalize_schedule(), _weekly_index() (+1 more)

### Community 44 - "backend/battery_alerts.py"
Cohesion: 0.10
Nodes (12): claim(), ensure_schema(), _event(), observe(), record_publish(), record_result(), valid_percent(), accepts_result() (+4 more)

### Community 45 - "band_distance.py"
Cohesion: 0.13
Nodes (12): build_model_from_samples(), calibrate_mode(), distance_to_rssi(), fetch_snapshot(), find_bands(), format_distance(), format_rssi(), load_calibration() (+4 more)

### Community 46 - "test_gateways_ui.py"
Cohesion: 0.11
Nodes (11): _delta_xy(), handler(), _moved(), FakeApp, FakePage, find_gd(), main(), find_diagnostic() (+3 more)

### Community 47 - "test_gateway_calibration.py"
Cohesion: 0.11
Nodes (11): backend_checks(), check_migration_of_old_database(), _FakeApp, _FakePage, _find_by_data(), main(), _map(), _registry() (+3 more)

### Community 48 - "ble_policy_host_test.cpp"
Cohesion: 0.30
Nodes (15): accepted_ack_counts_even_if_the_link_has_disconnected(), ack_arriving_after_revocation_is_not_admitted(), invalid_frames_leave_the_current_write_pending(), main(), non_ack_reply_does_not_advance_the_pulse_train(), notify_ack(), policy(), prepare_vibration() (+7 more)

### Community 49 - "bands_view"
Cohesion: 0.17
Nodes (20): can_manage_admins(), bands_view(), _apply(), _band_row(), _change_assignment(), _delete_band(), _edit_band(), _loop() (+12 more)

### Community 50 - "network_fix.py"
Cohesion: 0.14
Nodes (14): _adapter_candidates(), _bridge_health(), _check_port(), _diagnose(), _get_ethernet_adapters(), _is_windows(), _log_file(), network_fix_view() (+6 more)

### Community 51 - "log"
Cohesion: 0.12
Nodes (14): dispatch_gas_siren(), gateway_alarm(), log(), main(), _publish_alarm(), Server, _start_bale_notify(), _run() (+6 more)

### Community 52 - "provisioner.py"
Cohesion: 0.16
Nodes (9): bundle_dir(), bundle_status(), _env(), find_tools(), flash_command(), flash_gateway(), flash_ok(), load_manifest() (+1 more)

### Community 53 - "discovery.cpp"
Cohesion: 0.14
Nodes (8): DiscoveryClient, PollResult, Failure, Idle, Pending, Success, started_ms_, udp_

### Community 54 - "operational_alerts.py"
Cohesion: 0.17
Nodes (12): _gateway_records(), _health_records(), _insert_or_update(), _iso(), _location(), note_gateway_seen(), _positive_epoch(), _row_to_alert() (+4 more)

### Community 55 - "BrokerDiscoveryRetry"
Cohesion: 0.13
Nodes (12): BrokerDiscoveryRetry, force_due_, host_, kRetryMs, kRevalidateMs, last_attempt_ms_, last_success_ms_, network_ready_ (+4 more)

### Community 56 - "os"
Cohesion: 0.11
Nodes (3): NoDefaultOperationalDataTests, _fresh(), main()

### Community 57 - "views/live.py"
Cohesion: 0.18
Nodes (13): _band_row(), _device_row(), _dur(), _epoch(), _feed_row(), _gw_row(), live_view(), _apply() (+5 more)

### Community 58 - "test_bands_ui.py"
Cohesion: 0.11
Nodes (7): band(), FakeApp, FakePage, labels_order(), live_doc(), norm(), texts_visible()

### Community 59 - "test_definitions_ui.py"
Cohesion: 0.11
Nodes (6): FakeApp, FakePage, labels_order(), norm(), opts_text(), texts_visible()

### Community 60 - "ingest"
Cohesion: 0.15
Nodes (9): _decode_spo2(), ingest(), _manual_result_for(), _sensor_reading(), latest_by_mac(), matching_request(), record_health(), record_result() (+1 more)

### Community 61 - "error"
Cohesion: 0.11
Nodes (10): error(), _log(), mask_mac(), warn(), run_network_check(), discover_gateways(), _note_bridge(), send_gateway_measure() (+2 more)

### Community 62 - "MqttPacketGuard"
Cohesion: 0.13
Nodes (11): PolicyNetworkClient, guard, MqttPacketGuard, error_, header_bytes_, kBufferBytes, multiplier_, phase_ (+3 more)

### Community 63 - "build_provisioner_bundle.py"
Cohesion: 0.23
Nodes (11): arduino_cli(), compile_sketch(), copy_firmware(), core_version(), ensure_tools(), fetch(), fw_version(), log() (+3 more)

### Community 64 - "time"
Cohesion: 0.18
Nodes (7): due(), fetch_lock_flag(), interval(), _load(), refresh(), _save(), status()

### Community 65 - "alert_contacts.py"
Cohesion: 0.22
Nodes (9): alert_recipients(), _group(), hse_contacts(), _match_score(), _norm(), resolve_alert_contact(), _scope(), _valid() (+1 more)

### Community 67 - "DiagnosticUITests"
Cohesion: 0.16
Nodes (7): App, DiagnosticUITests, request(), find_data(), Page, text(), walk()

### Community 68 - "discover_network_gateways"
Cohesion: 0.12
Nodes (8): _child_process_options(), _current_wifi(), discover_network_gateways(), _host_ip_candidates(), netinfo(), _run_cmd(), _suggest_mqtt_host(), PortableResourcesTests

### Community 69 - "re"
Cohesion: 0.14
Nodes (8): _linux_ports(), list_serial_ports(), _parse_windows_ports(), read_chip_info(), _run(), _serial_error_hint(), _text(), main()

### Community 70 - "discover_gateways"
Cohesion: 0.14
Nodes (4): set_modem_bits(), _broadcast_targets(), discover_gateways(), _parse_reply()

### Community 71 - "NimBLEScan"
Cohesion: 0.12
Nodes (8): NimBLEScan, active, callback, max_results, scanning, starts, stops, NimBLEScanCallbacks

### Community 72 - "socket"
Cohesion: 0.16
Nodes (7): collect_diagnostics(), _loopback_host(), _network_summary(), _package_version(), advertise(), get_local_ip(), resolve()

### Community 73 - "pubspec.yaml"
Cohesion: 0.11
Nodes (17): dependencies, flutter, description, environment, flutter, sdk, flutter, assets (+9 more)

### Community 74 - "mock_data.py"
Cohesion: 0.12
Nodes (7): attendance_summary(), _build_zone_log(), dept_summary(), _hm(), kpis(), _series(), zone_usage()

### Community 75 - "test_provisioning_ui.py"
Cohesion: 0.21
Nodes (10): controls_of(), FakeApp, main(), norm(), test_deleted_or_unknown_gateway_cannot_be_flashed(), test_gateway_identity_comes_only_from_registered_rows(), test_registry_refresh_loads_new_entries_and_preserves_valid_selection(), texts_of() (+2 more)

### Community 76 - "gateway_temp_measure"
Cohesion: 0.15
Nodes (9): _calibrated(), _calibration_fields(), gateway_temp_measure(), create(), ensure_schema(), expire(), publish_failed(), record_result() (+1 more)

### Community 77 - "test_frozen_bundle.py"
Cohesion: 0.15
Nodes (5): AssemblerTests, Crc16Tests, fb(), LiveBatteryReplyTests, ParseFrameTests

### Community 78 - "main"
Cohesion: 0.15
Nodes (11): session_path(), warning(), main(), _apply_cloud_lock(), _closed(), _do_logout(), _on_signal(), _save() (+3 more)

### Community 80 - "upsert_gateway"
Cohesion: 0.13
Nodes (8): _calib_offset(), gateway_ids(), _next_gw_id(), _norm_gw(), _pos_of(), remove_gateway(), upsert_gateway(), _valid_gw()

### Community 81 - "gateway_monitor.py"
Cohesion: 0.17
Nodes (7): download(), main(), fetch_snapshot(), find_phone_gateway(), format_rssi(), format_uptime(), main()

### Community 82 - "GatewayDiscoveryTests"
Cohesion: 0.27
Nodes (4): GatewayDiscoveryTests, reply(), reply(), _packet()

### Community 85 - "NimBLEClient"
Cohesion: 0.13
Nodes (9): WarmClient, client, discovered, mac, NimBLEClient, connect_calls, connect_ok, connected (+1 more)

### Community 86 - "Parsed"
Cohesion: 0.17
Nodes (11): batteryFromReply(), buildFrame(), crc16(), Parsed, cmd1, cmd2, crc_ok, data (+3 more)

### Community 87 - "NimBLEAddress"
Cohesion: 0.15
Nodes (6): NimBLEAddress, mac_, NimBLEAdvertisedDevice, addr_, rssi_, rssi_reads

### Community 89 - "Vitals"
Cohesion: 0.14
Nodes (14): Vitals, battery, battery_ok, dev_fw, dev_hw, dev_maker, hrv, hrv_ack (+6 more)

### Community 90 - ".value"
Cohesion: 0.29
Nodes (3): FakeApp, MonitoringUiTests, walk()

### Community 91 - "ProfileNavigationTests"
Cohesion: 0.23
Nodes (5): active_labels(), Page, ProfileNavigationTests, texts(), walk()

### Community 92 - "backend/gateway_diagnostics.py"
Cohesion: 0.26
Nodes (9): gateway_diagnostic(), create(), _devices(), ensure_schema(), expire(), publish_failed(), record_result(), _row() (+1 more)

### Community 93 - "netcheck.py"
Cohesion: 0.19
Nodes (6): _env(), internet_available(), last_check_age(), _probe(), _probe_tcp(), _probe_url()

### Community 94 - "test_multidev_ui.py"
Cohesion: 0.18
Nodes (6): FakeApp, FakePage, iso(), make_doc(), norm(), texts()

### Community 95 - "band_scan_check.py"
Cohesion: 0.27
Nodes (7): analyse(), collect(), main(), norm_mac(), parse_line(), read_broker(), render()

### Community 96 - "protocol_host_test.cpp"
Cohesion: 0.26
Nodes (5): FakeSerial, expect(), fromHex(), main(), toHex()

### Community 97 - "definitions_view"
Cohesion: 0.36
Nodes (12): definitions_view(), _add(), _apply(), _cat_row(), _delete(), _edit(), _kind_of_tab(), _loop() (+4 more)

### Community 99 - "features_probe.py"
Cohesion: 0.35
Nodes (9): build(), connect_with_retry(), crc16(), decode(), enumerate_services(), find(), log(), main() (+1 more)

### Community 100 - "band_rssi_monitor.py"
Cohesion: 0.24
Nodes (3): KalmanFilter, monitor(), rssi_to_distance()

### Community 101 - "NimBLERemoteCharacteristic"
Cohesion: 0.24
Nodes (6): NimBLERemoteCharacteristic, callback_, on_write, read_calls, read_value, subscribe_calls

### Community 103 - "main"
Cohesion: 0.18
Nodes (3): main(), __init__(), FakePage

### Community 105 - "exception"
Cohesion: 0.27
Nodes (7): exception(), instrument_ui(), _wrap(), _async_handler(), _handler(), _await_result(), ui_interaction()

### Community 110 - "test_map_live.py"
Cohesion: 0.22
Nodes (3): FakeApp, FakePage, walk()

### Community 113 - "gateway_discovery_protocol.h"
Cohesion: 0.28
Nodes (8): buildGatewayDiscoveryReply(), GatewayDiscoveryInfo, fw, gw, ip, mac, mqtt_connected, gatewayDiscoveryToken()

### Community 114 - "gateway_discovery_protocol_host_test.cpp"
Cohesion: 0.28
Nodes (3): loopback_udp_exchange_uses_production_reply_builder(), main(), reply()

### Community 117 - "upsert_employee"
Cohesion: 0.32
Nodes (4): _delete_photos(), _photo_stem(), _store_photo(), upsert_employee()

### Community 118 - "queue.h"
Cohesion: 0.39
Nodes (5): QueueHandle_t, xQueueCreate(), xQueueReceive(), xQueueReset(), xQueueSend()

### Community 119 - "GatewayDiscoveryResponder"
Cohesion: 0.25
Nodes (4): GatewayDiscoveryResponder, fw_, gw_, udp_

### Community 120 - "NimBLEDevice.h"
Cohesion: 0.32
Nodes (3): NimBLERemoteService, ch_, NimBLEUUID

### Community 121 - "NimBLEDevice"
Cohesion: 0.25
Nodes (4): NimBLEDevice, client_idx, clients, scan

### Community 128 - "test_logs_ui.py"
Cohesion: 0.25
Nodes (3): find_back(), find_button(), norm()

### Community 129 - "test_map_zoom.py"
Cohesion: 0.36
Nodes (4): _app(), main(), _Page, _pin_centre()

### Community 131 - "replay_events.py"
Cohesion: 0.43
Nodes (5): main(), parse_line(), publish(), replay_demo(), replay_file()

### Community 132 - "test_band_distance.py"
Cohesion: 0.36
Nodes (4): calculate_distance(), get_distance_quality(), main(), on_advertisement()

### Community 133 - "battery_protocol_host_test.cpp"
Cohesion: 0.52
Nodes (4): decode(), expect(), fromHex(), main()

### Community 134 - "run_app"
Cohesion: 0.33
Nodes (5): _ensure(), install_hooks(), _hook(), _thread_hook(), run_app()

### Community 138 - "test_band_features.py"
Cohesion: 0.38
Nodes (3): explore_services(), main(), on_advertisement()

### Community 139 - "test_band_rssi.py"
Cohesion: 0.38
Nodes (3): get_rssi_color(), main(), on_advertisement()

### Community 140 - "JobState"
Cohesion: 0.33
Nodes (6): JobState, Connecting, Done, Failed, Idle, Measuring

### Community 141 - "FakeQueue"
Cohesion: 0.33
Nodes (4): FakeQueue, capacity, item_size, items

### Community 142 - "redact_text"
Cohesion: 0.33
Nodes (3): _make_logger(), redact_text(), _RedactingFormatter

### Community 149 - "Stage"
Cohesion: 0.40
Nodes (5): Stage, Done, Hr, Hrv, Spo2

### Community 157 - "start_demo.sh"
Cohesion: 1.00
Nodes (3): check(), is_up(), start_demo.sh script

### Community 161 - "progress_percent"
Cohesion: 0.50
Nodes (3): progress_percent(), note(), worker()

## Knowledge Gaps
- **269 isolated node(s):** `adv_count_`, `battery_at_`, `battery_step_`, `cancelled_`, `clients_` (+264 more)
  These have ≤1 connection - possible missing edges. (Counts symbols only; 1362 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **56 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BleCentral` connect `BleCentral` to `diagnostic_probe_connects_without_any_battery_read`, `MqttLink`, `NimBLERemoteCharacteristic`, `NimBLEScan`, `ScanPolicy`, `JobState`, `Arduino.h`, `ble_policy_host_test.cpp`, `Stage`, `NimBLEClient`, `queue.h`, `Vitals`, `ble_central.cpp`?**
  _High betweenness centrality (0.093) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `BleCentral` (e.g. with `diagnostic_probe_connects_without_any_battery_read()` and `diagnostic_probe_never_reports_gatt_battery()`) actually correct?**
  _`BleCentral` has 3 INFERRED edges - model-reasoned connections that need verification._
- **What connects `adv_count_`, `battery_at_`, `battery_step_` to the rest of the system?**
  _269 weakly-connected nodes found - possible missing edges._
- **Should `sys` be split into smaller, more focused modules?**
  _Cohesion score 0.06471306471306472 - nodes in this community are weakly interconnected._
- **Why does `MqttLink` connect `MqttLink` to `BleCentral`, `temp_measure_host_test.cpp`, `ScanPolicy`, `Arduino.h`, `DiagnosticCommand`, `VibrationCommand`, `ManualMeasureCommand`, `ble_central.cpp`, `MqttPacketGuard`?**
  _High betweenness centrality (0.036) - this node is a cross-community bridge._
- **Should `BleCentral` be split into smaller, more focused modules?**
  _Cohesion score 0.025152625152625153 - nodes in this community are weakly interconnected._
- **Why does `txt()` connect `txt` to `open_employee_form`, `definitions_view`, `LoginUiTests`, `flet`, `App`, `settings_view`, `is_phone`, `fa_num`, `main`, `gateways_view`, `bands_view`, `network_fix.py`, `employees_view`, `map.py`, `views/live.py`, `src/main.py`, `login.py`?**
  _High betweenness centrality (0.034) - this node is a cross-community bridge._