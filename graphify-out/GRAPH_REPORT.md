# Graph Report - rosetash-health-monitoring  (2026-12-07)

## Corpus Check
- cluster-only mode — file stats not available

## Summary
- 3522 nodes · 8515 edges · 159 communities (109 shown, 50 thin omitted)
- Extraction: 91% EXTRACTED · 9% INFERRED · 0% AMBIGUOUS · INFERRED: 732 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `c89cff3c`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Community 0
- Community 1
- Community 2
- Community 3
- Community 4
- Community 5
- Community 6
- Community 7
- Community 8
- Community 9
- Community 10
- Community 11
- Community 12
- Community 13
- Community 14
- Community 15
- Community 16
- Community 17
- Community 18
- Community 19
- Community 20
- Community 21
- Community 22
- Community 23
- Community 24
- Community 25
- Community 26
- Community 27
- Community 28
- Community 29
- Community 30
- Community 31
- Community 32
- Community 33
- Community 34
- Community 35
- Community 36
- Community 37
- Community 38
- Community 39
- Community 40
- Community 41
- Community 42
- Community 43
- Community 44
- Community 45
- Community 46
- Community 47
- Community 48
- Community 49
- Community 50
- Community 51
- Community 52
- Community 53
- Community 54
- Community 55
- Community 56
- Community 57
- Community 58
- Community 59
- Community 60
- Community 61
- Community 62
- Community 63
- Community 64
- Community 65
- Community 66
- Community 67
- Community 68
- Community 69
- Community 70
- Community 71
- Community 72
- Community 73
- Community 74
- Community 75
- Community 76
- Community 77
- Community 78
- Community 79
- Community 80
- Community 81
- Community 82
- Community 83
- Community 84
- Community 85
- Community 86
- Community 87
- Community 88
- Community 89
- Community 90
- Community 91
- Community 92
- Community 93
- Community 94
- Community 95
- Community 96
- Community 97
- Community 98
- Community 99
- Community 100
- Community 101
- Community 102
- Community 103
- Community 104
- Community 105
- Community 106
- Community 107
- Community 108
- Community 109
- Community 110
- Community 111
- Community 112
- Community 113
- Community 114
- Community 115
- Community 116
- Community 117
- Community 118
- Community 119
- Community 120
- Community 121
- Community 122
- Community 123
- Community 124
- Community 125
- Community 126
- Community 127
- Community 128
- Community 129
- Community 130
- Community 131
- Community 132
- Community 133
- Community 134
- Community 135
- Community 136
- Community 137
- Community 138
- Community 139
- Community 140
- Community 141
- Community 143
- Community 144
- Community 145
- Community 146
- Community 147
- Community 148
- Community 149
- Community 150
- Community 151
- Community 152
- Community 153
- Community 154

## God Nodes (most connected - your core abstractions)
1. `BleCentral` - 149 edges
2. `txt()` - 135 edges
3. `fa_num()` - 87 edges
4. `MqttLink` - 65 edges
5. `card()` - 45 edges
6. `millis()` - 44 edges
7. `db()` - 37 edges
8. `db()` - 37 edges
9. `controls()` - 35 edges
10. `employees_view()` - 34 edges

## Surprising Connections (you probably didn't know these)
- `request()` --calls--> `sign_request()`  [INFERRED]
  tests/test_ble_discovery.py → src/bridge_auth.py
- `main()` --uses--> `DiscoveryServer`  [INFERRED]
  backend/bridge.py → src/tools/discovery_udp.py
- `acknowledge_live_alert()` --calls--> `can_manage_employee_scanning()`  [INFERRED]
  backend/bridge.py → src/admin_roles.py
- `discover_bands_for_admin()` --calls--> `discover_nearby()`  [INFERRED]
  backend/bridge.py → src/ble_discovery.py
- `discover_network_gateways()` --calls--> `can_manage_gateways()`  [INFERRED]
  backend/bridge.py → src/admin_roles.py

## Import Cycles
- None detected.

## Communities (159 total, 50 thin omitted)

### Community 1 - "Community 1"
Cohesion: 0.04
Nodes (39): configLoad(), copyStr(), validGatewayId(), diagnosticRequestId(), parseDiagnosticCommand(), buildGatewayDiscoveryReply(), GatewayDiscoveryInfo, fw (+31 more)

### Community 2 - "Community 2"
Cohesion: 0.03
Nodes (68): BleCentral, adv_count_, cancelled_, clients_, connected_mac_, connecting_, control_ready_, counter_ (+60 more)

### Community 3 - "Community 3"
Cohesion: 0.06
Nodes (42): att_chip(), pill(), stat_card(), attendance_summary(), dialog_w(), filter_row(), flow(), is_phone() (+34 more)

### Community 4 - "Community 4"
Cohesion: 0.05
Nodes (22): _capture_firmware_logs(), _capture_online_firmware_logs(), collect_diagnostics(), _loopback_host(), _network_summary(), _package_version(), gateway_diagnostic(), _broadcast_targets() (+14 more)

### Community 5 - "Community 5"
Cohesion: 0.05
Nodes (30): start_tunnel_when_ready(), bridge_healthy(), configure_state(), hidden_process(), initialize(), LocalServices, _pid_alive(), port_open() (+22 more)

### Community 6 - "Community 6"
Cohesion: 0.08
Nodes (21): failName(), MqttLink, base_, ble_, buffer_ready_, cfg_, connect_failed_, diagnostics_ (+13 more)

### Community 7 - "Community 7"
Cohesion: 0.05
Nodes (35): can_backup(), can_edit_map(), can_manage_remote(), can_view_logs(), can_view_settings(), _ensure_dir(), ensure_has_role(), get_admin_name() (+27 more)

### Community 8 - "Community 8"
Cohesion: 0.09
Nodes (45): make(), avatar_circle(), kv_row(), mini_caption(), person_avatar(), rel_age(), rssi_quality(), status_chip() (+37 more)

### Community 9 - "Community 9"
Cohesion: 0.06
Nodes (42): _allowed(), gateway_diagnostics_card(), current(), run(), scan(), set_busy(), show(), show_devices() (+34 more)

### Community 10 - "Community 10"
Cohesion: 0.07
Nodes (32): validate_gw_id(), _bundle_card(), _chip(), _field(), _help_card(), _identity_compatible(), _identity_warnings(), _net_card() (+24 more)

### Community 11 - "Community 11"
Cohesion: 0.08
Nodes (28): HealthSchedule, count_, cursor_, enabled_, interval_ms_, snapshot_, started_ms_, manualMeasureAllowed() (+20 more)

### Community 12 - "Community 12"
Cohesion: 0.06
Nodes (14): get_lock_url(), get_or_create_key(), lock(), unlock(), verify_key(), _key_path(), _load_key(), _message() (+6 more)

### Community 13 - "Community 13"
Cohesion: 0.05
Nodes (27): acknowledge_alert(), delete_band(), delete_catalog(), delete_employee(), delete_gateway(), _delete_json(), _env(), _fetch() (+19 more)

### Community 14 - "Community 14"
Cohesion: 0.07
Nodes (12): download(), main(), main(), main(), MigrationTests, main(), touch(), fetch_snapshot() (+4 more)

### Community 15 - "Community 15"
Cohesion: 0.04
Nodes (48): defaults, env, needs, runs-on, steps, timeout-minutes, run, PYTHONDONTWRITEBYTECODE (+40 more)

### Community 16 - "Community 16"
Cohesion: 0.08
Nodes (22): _band_location(), _bands_known_view(), _decode_spo2(), dispatch_alert_notifications(), dispatch_battery_alerts(), _employee_status(), _employee_vitals(), _employees_view() (+14 more)

### Community 17 - "Community 17"
Cohesion: 0.06
Nodes (36): DiagnosticAction, Logs, None, Probe, Scan, DiagnosticCommand, action, mac (+28 more)

### Community 18 - "Community 18"
Cohesion: 0.08
Nodes (28): build(), connect_with_retry(), crc16(), decode(), enumerate_services(), find(), log(), main() (+20 more)

### Community 19 - "Community 19"
Cohesion: 0.08
Nodes (34): CommandOffer, Accepted, Busy, Completed, Conflict, Duplicate, CommandTake, Expired (+26 more)

### Community 20 - "Community 20"
Cohesion: 0.06
Nodes (30): ManualMeasureCommand, mac, received_ms, request_id, ttl_ms, vitals, ManualMeasureOffer, Accepted (+22 more)

### Community 21 - "Community 21"
Cohesion: 0.08
Nodes (11): settings_view(), _add_admin(), _net_rm(), _open_add_dialog(), _remove_admin_click(), _sync_allowed_emails(), AdminProfileTests, walk() (+3 more)

### Community 22 - "Community 22"
Cohesion: 0.10
Nodes (19): fetch_bridge_snapshot(), main(), VisibilityTraceApp, list_serial_ports(), main(), normal_mac(), now_monotonic(), run_bridge_trace() (+11 more)

### Community 23 - "Community 23"
Cohesion: 0.10
Nodes (14): back_button(), card(), section_header(), build_drawer(), build_sidebar(), _nav_column(), changelog_view(), diagnostics_view() (+6 more)

### Community 24 - "Community 24"
Cohesion: 0.08
Nodes (25): _approx_m(), _device_row(), _entry_marker(), _gw_marker(), _gw_name(), _gw_row(), _label_chip(), _live_rows() (+17 more)

### Community 25 - "Community 25"
Cohesion: 0.09
Nodes (18): build_littlefs(), bundle_dir(), bundle_status(), config_json_text(), _env(), find_tools(), flash_command(), flash_gateway() (+10 more)

### Community 26 - "Community 26"
Cohesion: 0.07
Nodes (20): JobState, Connecting, Done, Failed, Idle, Measuring, RawFrame, c1 (+12 more)

### Community 27 - "Community 27"
Cohesion: 0.14
Nodes (18): Sighting, addr, mac, rssi, seen_ms, used, scan_and_job_policy(), diagnostic_and_employee_sightings_stay_separate_on_revocation() (+10 more)

### Community 28 - "Community 28"
Cohesion: 0.08
Nodes (20): app_version(), close(), diagnostics_snapshot(), _disabled(), _env(), export_zip(), _is_backup(), log_dir() (+12 more)

### Community 29 - "Community 29"
Cohesion: 0.05
Nodes (39): built_at, core, sha256, size, flash, baud, chip, files (+31 more)

### Community 30 - "Community 30"
Cohesion: 0.09
Nodes (18): acknowledge_live_alert(), bands_list(), catalogs_list(), command(), db(), discover_bands_for_admin(), discover_network_gateways(), employees_list() (+10 more)

### Community 31 - "Community 31"
Cohesion: 0.13
Nodes (14): main(), _cleanup_temp(), main(), main(), payload_files(), require(), validate_exe(), validate_payload() (+6 more)

### Community 32 - "Community 32"
Cohesion: 0.13
Nodes (4): by_tag(), LoginUiTests, MemoryConnection, walk()

### Community 33 - "Community 33"
Cohesion: 0.11
Nodes (22): emergency_banner(), battery_alert_panel(), battery_delivery_text(), txt(), _action_btn(), _alert_card(), _alert_location(), _alert_time() (+14 more)

### Community 34 - "Community 34"
Cohesion: 0.15
Nodes (20): error(), autostart(), _bin_name(), _bin_path(), bin_ready(), ensure_binary(), _env(), _exe() (+12 more)

### Community 35 - "Community 35"
Cohesion: 0.12
Nodes (8): App, BandScanUiTests, employee(), Page, PersonnelUITests, tagged(), text(), walk()

### Community 36 - "Community 36"
Cohesion: 0.10
Nodes (17): can_manage_employee_scanning(), can_manage_employee_schedules(), acknowledge_live_alert(), command(), db(), employee_scan_policy(), get_photo(), _monitoring_state() (+9 more)

### Community 37 - "Community 37"
Cohesion: 0.11
Nodes (19): _cat_field(), _dialog(), _downscale(), _jalali_year_now(), _mime_of(), _del(), open_employee_form(), _err() (+11 more)

### Community 38 - "Community 38"
Cohesion: 0.10
Nodes (15): _adapter_candidates(), _bridge_health(), _check_port(), _diagnose(), _get_ethernet_adapters(), _is_windows(), _log_file(), network_fix_view() (+7 more)

### Community 39 - "Community 39"
Cohesion: 0.08
Nodes (16): _child_process_options(), gateway_ids(), log(), main(), _norm_gw(), _pos_of(), publish(), publish_scan_policies() (+8 more)

### Community 40 - "Community 40"
Cohesion: 0.11
Nodes (17): clock_loop(), fa_clock(), fa_date(), gregorian_to_jalali(), _band_row(), _device_row(), _dur(), _epoch() (+9 more)

### Community 41 - "Community 41"
Cohesion: 0.12
Nodes (14): _delete_photos(), log(), main(), _photo_stem(), remove_band(), remove_employee(), scan_policy_loop(), _schedule_window_start() (+6 more)

### Community 42 - "Community 42"
Cohesion: 0.13
Nodes (10): _schedule_window_start(), active_employee_macs(), _as_tehran(), eligible_employee(), is_scheduled(), next_schedule_transition(), next_scheduled_start(), normalize_schedule() (+2 more)

### Community 43 - "Community 43"
Cohesion: 0.10
Nodes (12): can_delete_employees(), bands_list(), catalogs_list(), discover_bands_for_admin(), employees_list(), gateways_registry_list(), Handler, discover_nearby() (+4 more)

### Community 44 - "Community 44"
Cohesion: 0.15
Nodes (19): list_admins(), add_email(), allowed_emails(), _cf(), _cfg_path(), config(), ensure_config(), _find_app() (+11 more)

### Community 45 - "Community 45"
Cohesion: 0.13
Nodes (5): set_context(), active_navigation_view(), ensure_profile_origin(), App, _nav()

### Community 46 - "Community 46"
Cohesion: 0.07
Nodes (26): runs-on, steps, GITHUB_TOKEN, jobs, build, name, on, push (+18 more)

### Community 47 - "Community 47"
Cohesion: 0.19
Nodes (3): LocationPolicyTests, local_ts(), MonitoringRuntimeTests

### Community 48 - "Community 48"
Cohesion: 0.11
Nodes (12): DiscoveryClient, PollResult, Failure, Idle, Pending, Success, started_ms_, udp_ (+4 more)

### Community 49 - "Community 49"
Cohesion: 0.11
Nodes (15): buildFrame(), crc16(), Parsed, cmd1, cmd2, crc_ok, data, data_len (+7 more)

### Community 50 - "Community 50"
Cohesion: 0.08
Nodes (25): runs-on, steps, GITHUB_TOKEN, jobs, build, name, on, push (+17 more)

### Community 51 - "Community 51"
Cohesion: 0.11
Nodes (18): _ensure(), info(), install_hooks(), _hook(), _thread_hook(), session_path(), setup(), main() (+10 more)

### Community 52 - "Community 52"
Cohesion: 0.14
Nodes (13): _band_location(), _bands_known_view(), _decode_spo2(), dispatch_battery_alerts(), _employee_status(), _employee_vitals(), _employees_view(), _fresh_bands() (+5 more)

### Community 53 - "Community 53"
Cohesion: 0.14
Nodes (11): build_model_from_samples(), calibrate_mode(), fetch_snapshot(), find_bands(), format_distance(), format_rssi(), load_calibration(), main() (+3 more)

### Community 54 - "Community 54"
Cohesion: 0.11
Nodes (10): _delta_xy(), handler(), _moved(), FakeApp, FakePage, find_gd(), main(), norm() (+2 more)

### Community 55 - "Community 55"
Cohesion: 0.17
Nodes (6): GatewayDiscoveryTests, reply(), reply(), _packet(), _broadcast_targets(), discover_gateways()

### Community 56 - "Community 56"
Cohesion: 0.17
Nodes (20): can_manage_admins(), bands_view(), _apply(), _band_row(), _change_assignment(), _delete_band(), _edit_band(), _loop() (+12 more)

### Community 57 - "Community 57"
Cohesion: 0.12
Nodes (5): EmployeeDeletionHTTPTests, EmployeeLifecycleTests, IsolatedBridge, MonitoringHTTPTests, PolicyPublishingTests

### Community 58 - "Community 58"
Cohesion: 0.10
Nodes (11): texts_visible(), find_diagnostic(), find_back(), find_button(), texts(), controls(), FakeApp, FakePage (+3 more)

### Community 59 - "Community 59"
Cohesion: 0.11
Nodes (12): ingest(), ensure_schema(), expire(), latest_by_mac(), matching_request(), record_health(), record_result(), accepts_result() (+4 more)

### Community 60 - "Community 60"
Cohesion: 0.15
Nodes (13): ensure_schema(), _gateway_records(), _health_records(), _insert_or_update(), _iso(), _location(), note_gateway_seen(), _positive_epoch() (+5 more)

### Community 61 - "Community 61"
Cohesion: 0.12
Nodes (13): BrokerDiscoveryRetry, force_due_, host_, kRetryMs, kRevalidateMs, last_attempt_ms_, last_success_ms_, network_ready_ (+5 more)

### Community 62 - "Community 62"
Cohesion: 0.19
Nodes (17): main(), run_checks(), definitions_view(), _add(), _apply(), _cat_row(), _delete(), _edit() (+9 more)

### Community 63 - "Community 63"
Cohesion: 0.11
Nodes (7): band(), FakeApp, FakePage, labels_order(), live_doc(), norm(), texts_visible()

### Community 64 - "Community 64"
Cohesion: 0.11
Nodes (6): FakeApp, FakePage, labels_order(), norm(), opts_text(), texts_visible()

### Community 65 - "Community 65"
Cohesion: 0.38
Nodes (14): accepted_ack_counts_even_if_the_link_has_disconnected(), ack_arriving_after_revocation_is_not_admitted(), invalid_frames_leave_the_current_write_pending(), main(), non_ack_reply_does_not_advance_the_pulse_train(), notify_ack(), policy(), prepare_vibration() (+6 more)

### Community 66 - "Community 66"
Cohesion: 0.25
Nodes (11): arduino_cli(), compile_sketch(), copy_firmware(), core_version(), ensure_tools(), fetch(), fw_version(), log() (+3 more)

### Community 67 - "Community 67"
Cohesion: 0.22
Nodes (9): alert_recipients(), _group(), hse_contacts(), _match_score(), _norm(), resolve_alert_contact(), _scope(), _valid() (+1 more)

### Community 68 - "Community 68"
Cohesion: 0.12
Nodes (5): run_network_check(), discover_gateways(), DiagnosticsTests, diagnostic(), socket_hostname()

### Community 69 - "Community 69"
Cohesion: 0.16
Nodes (7): App, DiagnosticUITests, request(), find_data(), Page, text(), walk()

### Community 70 - "Community 70"
Cohesion: 0.23
Nodes (7): _button(), _controls(), _controls_text(), _GatewayUiApp, GatewayUiDiscoveryTests, blocked_search(), _walk_text()

### Community 71 - "Community 71"
Cohesion: 0.20
Nodes (7): AlertsTests, DashboardTests, fake_app(), ManualMeasurementTests, tagged(), text(), walk()

### Community 72 - "Community 72"
Cohesion: 0.12
Nodes (8): _child_process_options(), _current_wifi(), _host_ip_candidates(), netinfo(), publish(), _run_cmd(), _suggest_mqtt_host(), PortableResourcesTests

### Community 73 - "Community 73"
Cohesion: 0.19
Nodes (11): _gateway_records(), _health_records(), _insert_or_update(), _iso(), _location(), _positive_epoch(), _row_to_alert(), sync() (+3 more)

### Community 74 - "Community 74"
Cohesion: 0.12
Nodes (8): NimBLEScan, active, callback, max_results, scanning, starts, stops, NimBLEScanCallbacks

### Community 75 - "Community 75"
Cohesion: 0.12
Nodes (7): attendance_summary(), _build_zone_log(), dept_summary(), _hm(), kpis(), _series(), zone_usage()

### Community 77 - "Community 77"
Cohesion: 0.15
Nodes (4): DiscoveryTests, DiscoveryServer, _is_local_host(), run_server()

### Community 78 - "Community 78"
Cohesion: 0.15
Nodes (11): PolicyNetworkClient, guard, MqttPacketGuard, error_, header_bytes_, kBufferBytes, multiplier_, phase_ (+3 more)

### Community 80 - "Community 80"
Cohesion: 0.13
Nodes (8): gateway_ids(), _next_gw_id(), _norm_gw(), _pos_of(), publish_scan_policies(), remove_gateway(), upsert_gateway(), _valid_gw()

### Community 81 - "Community 81"
Cohesion: 0.16
Nodes (8): dispatch_alert_notifications(), _sync_operational_alerts(), expire(), accepts_result(), add_recipients(), ensure_schema(), record_result(), sync_episodes()

### Community 83 - "Community 83"
Cohesion: 0.13
Nodes (9): WarmClient, client, discovered, mac, NimBLEClient, connect_calls, connect_ok, connected (+1 more)

### Community 84 - "Community 84"
Cohesion: 0.15
Nodes (6): NimBLEAddress, mac_, NimBLEAdvertisedDevice, addr_, rssi_, rssi_reads

### Community 85 - "Community 85"
Cohesion: 0.19
Nodes (7): claim(), ensure_schema(), _event(), observe(), record_publish(), record_result(), valid_percent()

### Community 86 - "Community 86"
Cohesion: 0.24
Nodes (10): gateway_diagnostic(), create(), _devices(), ensure_schema(), expire(), _firmware_entries(), publish_failed(), record_result() (+2 more)

### Community 87 - "Community 87"
Cohesion: 0.19
Nodes (8): ingest(), _valid_rssi(), ensure_schema(), latest_by_mac(), matching_request(), record_health(), record_result(), note_gateway_seen()

### Community 88 - "Community 88"
Cohesion: 0.14
Nodes (14): Vitals, battery, battery_ok, dev_fw, dev_hw, dev_maker, hrv, hrv_ack (+6 more)

### Community 89 - "Community 89"
Cohesion: 0.15
Nodes (7): can_manage_gateways(), _current_wifi(), discover_network_gateways(), _host_ip_candidates(), netinfo(), _run_cmd(), _suggest_mqtt_host()

### Community 90 - "Community 90"
Cohesion: 0.19
Nodes (7): claim(), ensure_schema(), _event(), observe(), record_publish(), record_result(), valid_percent()

### Community 91 - "Community 91"
Cohesion: 0.24
Nodes (10): gateway_diagnostic(), create(), _devices(), ensure_schema(), expire(), _firmware_entries(), publish_failed(), record_result() (+2 more)

### Community 92 - "Community 92"
Cohesion: 0.29
Nodes (3): FakeApp, MonitoringUiTests, walk()

### Community 93 - "Community 93"
Cohesion: 0.18
Nodes (6): _env(), internet_available(), last_check_age(), _probe(), _probe_tcp(), _probe_url()

### Community 94 - "Community 94"
Cohesion: 0.23
Nodes (5): active_labels(), Page, ProfileNavigationTests, texts(), walk()

### Community 95 - "Community 95"
Cohesion: 0.21
Nodes (10): exception(), instrument_ui(), _wrap(), _async_handler(), _handler(), _await_result(), ui_interaction(), collect_and_export() (+2 more)

### Community 96 - "Community 96"
Cohesion: 0.15
Nodes (7): _log(), mask_mac(), warn(), warning(), request_manual_measurement(), send_measure(), send_vibrate()

### Community 97 - "Community 97"
Cohesion: 0.19
Nodes (5): App, DiagnosticsViewTests, find_data(), Page, walk()

### Community 98 - "Community 98"
Cohesion: 0.18
Nodes (6): FakeApp, FakePage, iso(), make_doc(), norm(), texts()

### Community 99 - "Community 99"
Cohesion: 0.24
Nodes (7): employee_scan_policy(), _mac_scan_eligible(), _monitoring_state(), _monitoring_state_for_mac(), _norm_mac(), _released_band(), request_measurement()

### Community 100 - "Community 100"
Cohesion: 0.24
Nodes (6): NimBLERemoteCharacteristic, callback_, on_write, read_calls, read_value, subscribe_calls

### Community 101 - "Community 101"
Cohesion: 0.25
Nodes (5): distance_to_rssi(), calculate_distance(), get_distance_quality(), main(), on_advertisement()

### Community 103 - "Community 103"
Cohesion: 0.24
Nodes (3): DiscoveryServer, _is_local_host(), run_server()

### Community 107 - "Community 107"
Cohesion: 0.27
Nodes (3): KalmanFilter, monitor(), rssi_to_distance()

### Community 108 - "Community 108"
Cohesion: 0.25
Nodes (5): _norm_level(), tail(), _level_color(), _line_row(), _fetch()

### Community 109 - "Community 109"
Cohesion: 0.53
Nodes (9): ble_bands_view(), connect_and_read(), current(), refresh_vitals(), run_scan(), pick(), send_vibrate(), set_busy() (+1 more)

### Community 111 - "Community 111"
Cohesion: 0.25
Nodes (4): NimBLEDevice, client_idx, clients, scan

### Community 112 - "Community 112"
Cohesion: 0.32
Nodes (4): _delete_photos(), _photo_stem(), _store_photo(), upsert_employee()

### Community 127 - "Community 127"
Cohesion: 0.33
Nodes (4): FakeQueue, capacity, item_size, items

### Community 128 - "Community 128"
Cohesion: 0.40
Nodes (3): NimBLERemoteService, ch_, NimBLEUUID

### Community 135 - "Community 135"
Cohesion: 0.40
Nodes (5): Stage, Done, Hr, Hrv, Spo2

### Community 143 - "Community 143"
Cohesion: 1.00
Nodes (3): check(), is_up(), start_demo.sh script

### Community 145 - "Community 145"
Cohesion: 0.50
Nodes (3): progress_percent(), note(), worker()

## Knowledge Gaps
- **261 isolated node(s):** `fw`, `gw`, `ip`, `mac`, `mqtt_connected` (+256 more)
  These have ≤1 connection - possible missing edges. (Counts symbols only; 1352 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **50 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BleCentral` connect `Community 2` to `Community 65`, `Community 1`, `Community 100`, `Community 6`, `Community 135`, `Community 74`, `Community 11`, `Community 83`, `Community 88`, `Community 26`, `Community 27`?**
  _High betweenness centrality (0.087) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `BleCentral` (e.g. with `diagnostic_probe_battery_is_optional_and_validated()` and `diagnostic_probe_connects_and_reads_only_standard_battery()`) actually correct?**
  _`BleCentral` has 3 INFERRED edges - model-reasoned connections that need verification._
- **What connects `fw`, `gw`, `ip` to the rest of the system?**
  _261 weakly-connected nodes found - possible missing edges._
- **Should `Community 0` be split into smaller, more focused modules?**
  _Cohesion score 0.05423094904160823 - nodes in this community are weakly interconnected._
- **Why does `txt()` connect `Community 33` to `Community 3`, `Community 37`, `Community 38`, `Community 7`, `Community 8`, `Community 9`, `Community 40`, `Community 10`, `Community 12`, `Community 45`, `Community 109`, `Community 108`, `Community 51`, `Community 21`, `Community 23`, `Community 56`, `Community 24`, `Community 62`?**
  _High betweenness centrality (0.043) - this node is a cross-community bridge._
- **Should `Community 1` be split into smaller, more focused modules?**
  _Cohesion score 0.03932584269662921 - nodes in this community are weakly interconnected._
- **Why does `LoginUiTests` connect `Community 32` to `Community 0`?**
  _High betweenness centrality (0.024) - this node is a cross-community bridge._