// Roztash factory health-monitoring gateway — ESP32 firmware skeleton.
//
// Roles:
//   A) continuous BLE scan for PDMB1062 bands  -> presence/RSSI batches (MQTT)
//   B) periodic "health windows": each known band is connected in turn, a
//      heart-rate measurement is started and its samples are collected, then
//      the band is released (disconnected) so advertising resumes.
//   C) remote commands on roztash/<gw>/cmd — currently "vibrate" (find-device):
//      connect, send (05,50), the band buzzes and acks, disconnect.
//   D) Ethernet setup uses the W5500 with DHCP; broker auto-discovery runs
//      only after Ethernet has received an IP address.
//
// Reference docs: docs/gateway-design.md, docs/band-protocol.md,
//                 docs/gateway-provisioning.md.
// Toolchain: arduino-cli + esp32 core 3.x + NimBLE-Arduino >= 2.1,
//            PubSubClient, ArduinoJson >= 7.
#include <Arduino.h>
#include <Network.h>
#include <ETH.h>
#include <SPI.h>
#include <esp_task_wdt.h>
#include "gas_monitor.h"
#include "conn_slots.h"
#include <time.h>
#include <math.h>
#include <DHT.h>

#include "ble_central.h"
#include "config.h"
#include "mqtt_link.h"
#include "discovery.h"
#include "broker_discovery_retry.h"
#include "wifi_update.h"

const char* kFwVersion = "0.7.1-wifi-update";

// Per-slot tracking for round/attempt info (must be before first use in functions).
struct SlotJob {
  roztash::PolicyMac mac{};
  uint8_t attempt = 0;
  uint32_t round = 0;
};

// ── سیم‌بندی ──
// W5500 از پین‌های ۹ تا ۱۳ استفاده می‌کند. سه ماژول زیر روی پین‌های آزاد:
//   DHT11 داده  → GPIO 16 (+ به 3.3V، - به GND)
//   سنسور گاز DO → GPIO 4  (VCC به 5V، GND به GND)
//   رلهٔ آژیر   → GPIO 5   (از طریق ترانزیستور/MOSFET و دیود آزاد‌چرخ؛ نه مستقیم)
// سطح فعال رله و سنسور گاز را با ماژول خود تأیید کنید.

// ── سنسور دما و رطوبت DHT11 ──
// DHT11 حداقل هر ۲ ثانیه یک‌بار می‌تواند خوانده شود.
#ifndef DHT_PIN
#define DHT_PIN 16
#endif
#ifndef DHT_TYPE
#define DHT_TYPE DHT11
#endif

static DHT dht(DHT_PIN, DHT_TYPE);

// ── سنسور گاز (خروجی دیجیتال DO) ──
// بیشتر ماژول‌های MQ: DO هنگام عبور از آستانه به LOW می‌رود (GAS_ACTIVE_LOW=1).
#ifndef GAS_DO_PIN
#define GAS_DO_PIN 4
#endif
#ifndef GAS_ACTIVE_LOW
#define GAS_ACTIVE_LOW 1
#endif

// ── رلهٔ آژیر ──
// رله با سطح HIGH وصل می‌شود (RELAY_ACTIVE_HIGH=1). هنگام راه‌اندازی خاموش است.
#ifndef ALARM_RELAY_PIN
#define ALARM_RELAY_PIN 5
#endif
#ifndef RELAY_ACTIVE_HIGH
#define RELAY_ACTIVE_HIGH 1
#endif

static void setAlarmRelay(bool on) {
  digitalWrite(ALARM_RELAY_PIN, (on == (RELAY_ACTIVE_HIGH != 0)) ? HIGH : LOW);
}

static bool readGasDetected() {
  const int level = digitalRead(GAS_DO_PIN);
  return GAS_ACTIVE_LOW ? level == LOW : level == HIGH;
}

// SpO2 (+ HRV) runs in every health window, as required: every heart-rate
// window also reports blood oxygen. Raising this N throttles it to every Nth
// window if battery use becomes a problem. Battery and device information are
// read on every connect (cheap GATT reads).
static const uint16_t kVitalsEveryN = 1;

static GatewayConfig cfg;
// Slot planner: up to kBuildMaxConn (9) concurrent connections.
// One slot reserved for manual when max_conn >= 2; rest for scheduled.
static roztash::SlotPlanner slots(kBuildMaxConn);

// BLE instances: one scan lane + multiple connection lanes (created dynamically).
static BleCentral ble_scan;           // continuous passive scan + policy
static BleCentral ble_manual;         // manual HR/SpO2 lane: own connection, no scan
static BleCentral* scheduled_lanes[8] = {nullptr};  // up to 8 scheduled lanes (kBuildMaxConn - 1)
static int num_scheduled_lanes = 0;
static MqttLink mqtt;
static roztash::WifiUpdateManager wifi_update;
static bool ota_confirmed = false;

// وضعیت پنل وب حالت آپدیت (JSON کوتاه؛ فقط همین چند فیلد).
static String wifiStatusJson() {
  String json = "{";
  json += "\"version\":\"" + String(kFwVersion) + "\",";
  json += "\"gw\":\"" + String(cfg.gw_id) + "\",";
  json += "\"uptime_s\":" + String(millis() / 1000UL) + ",";
  json += "\"heap_free\":" + String((unsigned)ESP.getFreeHeap()) + ",";
  json += "\"eth_ip\":\"" + ETH.localIP().toString() + "\",";
  json += "\"mqtt_online\":" + String(mqtt.online() ? "true" : "false");
  json += "}";
  return json;
}

static void wifiUpdateEvent(const char* type, const char* detail) {
  mqtt.publishEvent(type, "", detail);
}

static uint32_t last_presence_ms = 0;
static uint32_t last_status_ms = 0;
static uint32_t last_dht_read_ms = 0;
static const uint32_t kSensorPeriodMs = 2000;  // DHT11 minimum sample gap
static bool dht_read_done = false;
static bool dht_valid = false;
static float dht_temperature = 0.0f;
static float dht_humidity = 0.0f;
static roztash::HealthSchedule health_schedule;
static DiscoveryClient discovery;
static GatewayDiscoveryResponder gateway_discovery;
static roztash::BrokerDiscoveryRetry broker_retry;
static bool network_was_ready = false;
static char last_network_ip[16] = {0};
static uint32_t last_gateway_discovery_attempt_ms = 0;
static char resolved_mqtt_host[48] = {0};
static uint16_t resolved_mqtt_port = 1884;

// Round tracking for scheduled lanes.
static uint32_t current_round = 0;
static roztash::PolicyMac health_retry_mac{};
static bool health_retry_pending = false;

static SlotJob slot_jobs[9];  // kBuildMaxConn max

static const char* failReasonText(BleCentral::Fail fail) {
  switch (fail) {
    case BleCentral::Fail::Connect: return "connect_failed";
    case BleCentral::Fail::Subscribe: return "subscribe_failed";
    case BleCentral::Fail::Write: return "write_failed";
    case BleCentral::Fail::Timeout: return "timeout";
    case BleCentral::Fail::Policy: return "policy_revoked";
    default: return "measure_failed";
  }
}

static void scheduledAttemptFailed(const roztash::PolicyMac& mac, uint32_t round,
                                   uint8_t attempt, const char* reason) {
  mqtt.publishMeasureAttempt(mac.data(), round, attempt, "fail", reason);
  if (attempt == 1) {
    health_retry_mac = mac;
    health_retry_pending = true;
    Serial.printf("[round %lu] attempt 1 failed (%s); retrying once\n",
                  (unsigned long)round, reason);
    return;
  }
  health_schedule.markFailed(mac);
  mqtt.publishEvent("measure_fail", mac.data(), reason);
  Serial.printf("[round %lu] attempt 2 failed (%s); band carried to next round\n",
                (unsigned long)round, reason);
}

static bool bandHeldByAny(const char* mac) {
  if (bandHeld(ble_manual, mac)) return true;
  for (int i = 0; i < num_scheduled_lanes; ++i) {
    if (bandHeld(*scheduled_lanes[i], mac)) return true;
  }
  return false;
}

static bool bandHeld(const BleCentral& lane, const char* mac) {
  return (lane.healthBusy() || lane.jobFinished()) && strcmp(lane.jobMac(), mac) == 0;
}

static void pickNextBandForSlot(int slot_index) {
  if (slot_index < 0 || slot_index >= num_scheduled_lanes) return;
  const uint32_t now = millis();
  const uint32_t round = health_schedule.generation();
  roztash::PolicyMac mac{};
  uint8_t attempt = 1;
  if (health_retry_pending) {
    mac = health_retry_mac;
    health_retry_pending = false;
    attempt = 2;
  } else if (!health_schedule.next(mqtt.policy(), now, mac)) {
    return;
  }
  if (bandHeldByAny(mac.data())) {
    scheduledAttemptFailed(mac, round, attempt, "band_busy_scheduled");
    return;
  }
  BleCentral& job = *scheduled_lanes[slot_index];
  if (!job.hasFreshSighting(mac.data(), now)) {
    // Absent band: not an attempt. It goes first next round.
    mqtt.publishEvent("measure_unavailable", mac.data(), "no fresh advertisement within 60s");
    health_schedule.markFailed(mac);
    return;
  }
  const bool vitals = (round % kVitalsEveryN) == 0;
  if (!job.startHealth(mac.data(), vitals)) {
    scheduledAttemptFailed(mac, round, attempt, "job_could_not_start");
    return;
  }
  slot_jobs[slot_index] = SlotJob{mac, attempt, round};
  char detail[32];
  snprintf(detail, sizeof detail, "slot=%d attempt=%u", slot_index, (unsigned)attempt);
  mqtt.publishEvent("lane_start", mac.data(), detail);
  Serial.printf("[round %lu] slot %d attempt %u started\n", (unsigned long)round, slot_index, (unsigned)attempt);
}

static void reportScheduledAttempt(const BleCentral& job, const SlotJob& j) {
  if (job.state() == BleCentral::JobState::Done) {
    health_schedule.markOk(j.mac, millis());
    mqtt.publishMeasureAttempt(j.mac.data(), j.round, j.attempt, "ok", "");
    Serial.printf("[round %lu] attempt %u ok\n", (unsigned long)j.round, (unsigned)j.attempt);
    return;
  }
  scheduledAttemptFailed(j.mac, j.round, j.attempt, failReasonText(job.failure()));
}

static void finishHealthJob(BleCentral& lane, const SlotJob& job, int slot_index) {
  if (lane.jobRevoked() || !mqtt.policy().allows(lane.jobMac(), millis())) {
    // Discard all results of revoked work; do not leak an off-duty sample.
    if (job.attempt)
      mqtt.publishMeasureAttempt(job.mac.data(), job.round, job.attempt, "lost", "policy_revoked");
  } else {
    mqtt.publishHealth(lane);
    mqtt.publishVitals(lane);
    if (job.attempt) reportScheduledAttempt(lane, job);
    else if (lane.state() == BleCentral::JobState::Failed)
      mqtt.publishEvent("measure_fail", lane.jobMac(), "");
    if (lane.state() != BleCentral::JobState::Failed && !lane.wearingOk())
      mqtt.publishEvent("wearing_error", lane.jobMac(), "");
  }
  char detail[24];
  snprintf(detail, sizeof detail, "slot=%d", slot_index);
  mqtt.publishEvent("lane_end", lane.jobMac(), detail);
}

static void drainSlotEvents() {
  roztash::SlotPlanner::Event events[16];
  int n = slots.drain(events, 16);
  for (int i = 0; i < n; ++i) {
    const auto& e = events[i];
    const char* from = roztash::slotStateName(e.from);
    const char* to = roztash::slotStateName(e.to);
    Serial.printf("[slot %d] %s -> %s (%s) mac=%s\n", e.slot, from, to, e.reason, e.mac);
  }
}

// Resolve MQTT host via discovery after DHCP is ready; keep config as fallback.
static void resolveMqttHost() {
  if (!discovery.active()) {
    if (!discovery.start()) {
      broker_retry.recordFailure(millis());
      Serial.println("[gw] broker discovery socket unavailable; retrying");
      return;
    }
    Serial.println("[gw] broker discovery query sent");
    return;
  }

  char discovered_host[sizeof(resolved_mqtt_host)] = {0};
  uint16_t discovered_port = cfg.mqtt_port;
  const auto result = discovery.poll(discovered_host, sizeof discovered_host, &discovered_port);
  if (result == DiscoveryClient::PollResult::Success) {
    broker_retry.recordSuccess(discovered_host, discovered_port, millis());
    strncpy(resolved_mqtt_host, discovered_host, sizeof(resolved_mqtt_host) - 1);
    resolved_mqtt_host[sizeof(resolved_mqtt_host) - 1] = '\0';
    resolved_mqtt_port = discovered_port;
    mqtt.setBroker(resolved_mqtt_host, resolved_mqtt_port);
    Serial.printf("[gw] broker: %s:%u (discovered)\n", resolved_mqtt_host,
                  resolved_mqtt_port);
  } else if (result == DiscoveryClient::PollResult::Failure) {
    broker_retry.recordFailure(millis());
    strncpy(resolved_mqtt_host, cfg.mqtt_host, sizeof(resolved_mqtt_host) - 1);
    resolved_mqtt_host[sizeof(resolved_mqtt_host) - 1] = '\0';
    resolved_mqtt_port = cfg.mqtt_port;
    mqtt.setBroker(resolved_mqtt_host, resolved_mqtt_port);
    Serial.printf("[gw] broker: %s:%u (config fallback; discovery retrying)\n",
                  resolved_mqtt_host, resolved_mqtt_port);
  }
}

// خواندن سنسور DHT11.
static int readDht(uint32_t now) {
  if (dht_read_done && uint32_t(now - last_dht_read_ms) < 2000)
    return dht_valid ? 2 : 0;
  last_dht_read_ms = now;
  dht_read_done = true;
  const float t = dht.readTemperature();
  const float h = dht.readHumidity();
  if (isnan(t) || isnan(h) || t < -40.0f || t > 80.0f || h < 0.0f || h > 100.0f) {
    Serial.println("[dht] read failed");
    return 0;
  }
  dht_temperature = t;
  dht_humidity = h;
  dht_valid = true;
  Serial.printf("[dht] temp=%.1f hum=%.1f\n", dht_temperature, dht_humidity);
  return 1;
}

static void setupWatchdog() {
  esp_task_wdt_config_t twdt = {
      .timeout_ms = 30000,
      .idle_core_mask = 0,
      .trigger_panic = true,
  };
  esp_task_wdt_reconfigure(&twdt);
  esp_task_wdt_add(NULL);
}

// Create scheduled lane instances based on current max_conn from planner.
static void createScheduledLanes() {
  // Clean up existing scheduled lanes (except scan lane).
  for (int i = 0; i < num_scheduled_lanes; ++i) {
    if (scheduled_lanes[i]) {
      delete scheduled_lanes[i];
      scheduled_lanes[i] = nullptr;
    }
  }
  num_scheduled_lanes = 0;

  int scheduled_cap = slots.scheduledCapacity();
  if (scheduled_cap > 8) scheduled_cap = 8;  // hard limit
  for (int i = 0; i < scheduled_cap; ++i) {
    scheduled_lanes[i] = new BleCentral();
    scheduled_lanes[i]->beginManual((uint32_t)cfg.measure_timeout_s * 1000UL);
    ble_scan.linkSlot(scheduled_lanes[i]);
    ++num_scheduled_lanes;
  }
  Serial.printf("[gw] created %d scheduled lanes (capacity=%d)\n", num_scheduled_lanes, scheduled_cap);
}

static void normalBegin() {
  ble_scan.begin(cfg.scan_interval_ms, cfg.scan_window_ms,
                 (uint32_t)cfg.measure_timeout_s * 1000UL);
  ble_scan.linkManual(&ble_manual);
  ble_manual.beginManual((uint32_t)cfg.measure_timeout_s * 1000UL);

  createScheduledLanes();

  // DHT11 — پین داده با مقاومت بالاکش (pull-up) بیرونی ۴٫۷ کیلواهم به ۳٫۳ ولت.
  dht.begin();
  pinMode(GAS_DO_PIN, INPUT);
  pinMode(ALARM_RELAY_PIN, OUTPUT);
  setAlarmRelay(false);
  last_dht_read_ms = 0;
  dht_read_done = false;
  dht_valid = false;

  broker_retry = roztash::BrokerDiscoveryRetry{};
  network_was_ready = false;
  last_presence_ms = millis();
  last_status_ms = millis();
  Serial.printf("[gw] BLE ready; DHT11 GPIO %d, gas DO GPIO %d, alarm relay GPIO %d; waiting for Ethernet DHCP\n",
                DHT_PIN, GAS_DO_PIN, ALARM_RELAY_PIN);
}

void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.printf("\n[gw] boot — fw %s\n", kFwVersion);
  roztash::otaOnBoot();

  if (!configLoad(cfg)) {
    Serial.println("[gw] valid configuration required; use the app to provision this gateway");
    while (true) delay(1000);
  }
  setupWatchdog();

  mqtt.begin(cfg, ble_scan, health_schedule);  // W5500 DHCP, then leased BLE policy
  wifi_update.begin(cfg.gw_id, kFwVersion, wifiUpdateEvent, wifiStatusJson);
  normalBegin();
  Serial.println("[gw] ready");
}

static void finishManualJob() {
  if (ble_manual.jobRevoked() || !mqtt.policy().allowsHealth(ble_manual.jobMac(), millis())) {
    mqtt.finishManualMeasure("measure_reject", "policy_revoked");
    return;
  }
  const bool health_published = mqtt.publishHealth(ble_manual);
  mqtt.publishVitals(ble_manual);
  if (ble_manual.state() == BleCentral::JobState::Done && ble_manual.validHrSampleCount() > 0 &&
      health_published)
    mqtt.finishManualMeasure("measure_done");
  else
    mqtt.finishManualMeasure("measure_fail", ble_manual.state() != BleCentral::JobState::Done
        ? "health_job_failed" : (ble_manual.validHrSampleCount() == 0
            ? "no_hr_samples" : "health_publish_failed"));
}

void loop() {
  mqtt.poll();
  wifi_update.loop();
  roztash::WifiUpdateCommand wifi_cmd;
  if (mqtt.takeWifiUpdate(wifi_cmd)) {
    if (!wifi_cmd.on) {
      wifi_update.stop("cmd_off");
    } else {
      char ap_ssid[33];
      if (wifi_cmd.ssid[0]) strlcpy(ap_ssid, wifi_cmd.ssid, sizeof ap_ssid);
      else snprintf(ap_ssid, sizeof ap_ssid, "Rosetash-%.22s", cfg.gw_id);
      if (!wifi_update.start(ap_ssid, wifi_cmd.password, wifi_cmd.duration_s))
        mqtt.publishEvent("wifi_ap_error", "", "start_failed");
    }
  }
  drainSlotEvents();
  const uint32_t now = millis();
  // فرمان دما (DHT11) و آژیر (رله) — مستقل از GATT، مثل بقیهٔ فرمان‌ها.
  // توجه: این بخش در ادغام شاخهٔ چند گیت‌وی جا افتاده بود و برگردانده شد.
  roztash::TempMeasureCommand temp_command;
  if (mqtt.takeTempMeasure(temp_command)) {
    const int dht_state = readDht(now);
    if (dht_state != 0) {
      mqtt.setSensorReading(true, dht_temperature, dht_humidity);
      mqtt.publishTempReading(temp_command.request_id, dht_temperature, dht_humidity);
      mqtt.requestStatusPublish();
    } else {
      mqtt.publishTempReject(temp_command.request_id, "dht_read_failed");
    }
    mqtt.finishTempMeasure();
  }
  bool alarm_on = false;
  if (mqtt.takeAlarm(alarm_on)) {
    setAlarmRelay(alarm_on);
    mqtt.setAlarmState(alarm_on);
    mqtt.publishEvent(alarm_on ? "alarm_on" : "alarm_off", "", "");
  }
  const auto* active_diagnostic = mqtt.activeDiagnostic();
  if (active_diagnostic &&
      active_diagnostic->action == roztash::DiagnosticAction::Scan &&
      ble_scan.diagnosticScanFinished()) {
    mqtt.finishDiagnosticScan(ble_scan);
    ble_scan.clearDiagnosticScanFinished();
  }
  const bool network_ready = mqtt.networkReady();
  if (network_ready) {
    const String ip = ETH.localIP().toString();
    if (last_network_ip[0] && ip != last_network_ip) {
      broker_retry.networkReady();
      discovery.cancel();
      Serial.printf("[gw] DHCP address changed: %s; refreshing broker discovery\n", ip.c_str());
    }
    strncpy(last_network_ip, ip.c_str(), sizeof(last_network_ip) - 1);
    last_network_ip[sizeof(last_network_ip) - 1] = '\0';
  } else last_network_ip[0] = '\0';
  if (network_ready && !network_was_ready) {
    broker_retry.networkReady();
  } else if (!network_ready && network_was_ready) {
    broker_retry.networkLost();
    discovery.cancel();
    gateway_discovery.stop();
    last_gateway_discovery_attempt_ms = 0;
  }
  network_was_ready = network_ready;
  if (network_ready && !gateway_discovery.active() &&
      (last_gateway_discovery_attempt_ms == 0 ||
       uint32_t(now - last_gateway_discovery_attempt_ms) >= 5000)) {
    last_gateway_discovery_attempt_ms = now ? now : 1;
    gateway_discovery.begin(cfg.gw_id, kFwVersion);
  }
  gateway_discovery.poll(mqtt.online());

  if (network_ready && (discovery.active() || broker_retry.due(now))) {
    resolveMqttHost();
  }

  // BLE control task enforces lease expiry even during network calls.

  // A) presence batch; period set by the app (/settings), default 10 s
  if (now - last_presence_ms >= mqtt.rssiPeriodMs()) {
    last_presence_ms = now;
    ble_scan.pruneStale(now, 60000);
    mqtt.publishPresence(ble_scan);
  }

  // B0) دما و رطوبت: خوانش هر ۲ ثانیه، مستقل از پنجرهٔ سلامت.
  if (!dht_read_done || uint32_t(now - last_dht_read_ms) >= kSensorPeriodMs) {
    const float prev_t = dht_temperature;
    const float prev_h = dht_humidity;
    const bool prev_valid = dht_valid;
    if (readDht(now) == 1) {
      mqtt.setSensorReading(true, dht_temperature, dht_humidity);
      if (!prev_valid || fabsf(dht_temperature - prev_t) >= 0.05f ||
          fabsf(dht_humidity - prev_h) >= 0.05f) {
        mqtt.requestStatusPublish();
      }
    }
  }

  // B1) گاز: خوانش هر ۲۰۰ میلی‌ثانیه، مستقل از BLE و پنجرهٔ سلامت.
  static roztash::GasMonitor gas_monitor;
  if (gas_monitor.due(now)) {
    const bool g = readGasDetected();
    if (gas_monitor.observe(now, g)) {
      mqtt.setGasDetected(g);
      mqtt.requestStatusPublish();
      Serial.printf("[gw] gas %s\n", g ? "detected" : "clear");
    }
  }

  // B) Scheduled health rounds using slot planner.
  // A round opens only when NO slots are busy (all Free).
  bool any_scheduled_busy = false;
  for (int i = 0; i < num_scheduled_lanes; ++i) {
    if (scheduled_lanes[i]->healthBusy() || scheduled_lanes[i]->jobFinished()) {
      any_scheduled_busy = true;
      break;
    }
  }
  if (!any_scheduled_busy && !mqtt.diagnosticActive() && !wifi_update.active() &&
      health_schedule.openIfDue(mqtt.policy(), millis())) {
    current_round = health_schedule.generation();
    Serial.printf("[gw] health round %lu open\n", (unsigned long)current_round);
    // Read DHT at round start (same time window as HR/SpO2).
    const int dht_state = readDht(now);
    if (dht_state != 0) mqtt.setSensorReading(true, dht_temperature, dht_humidity);
    else if (!dht_valid) mqtt.setSensorReading(false, 0.0f, 0.0f);
    mqtt.requestStatusPublish();
    // Pick first band for each free scheduled slot.
    for (int i = 0; i < num_scheduled_lanes; ++i) {
      if (!scheduled_lanes[i]->healthBusy()) {
        pickNextBandForSlot(i);
      }
    }
  }
  // A retry only makes sense inside the round that scheduled it.
  if (!health_schedule.active()) health_retry_pending = false;

  // Finish jobs on scheduled lanes and pick next.
  for (int i = 0; i < num_scheduled_lanes; ++i) {
    BleCentral& lane = *scheduled_lanes[i];
    if (lane.jobFinished()) {
      finishHealthJob(lane, slot_jobs[i], i);
      slot_jobs[i] = SlotJob{};
      lane.clearJob();
    } else if (!lane.healthBusy() && health_schedule.active()) {
      pickNextBandForSlot(i);
    }
  }

  // Commands and diagnostics stay on scan lane (ble_scan).
  if (!ble_scan.healthBusy()) {
    if (ble_scan.jobFinished()) {
      if (ble_scan.wasVibrate()) {
        if (ble_scan.vibrated()) mqtt.finishVibration(true, ble_scan.vibrateAcks());
        else if (ble_scan.jobRevoked() || (ble_scan.wasVibrateEmergency()
            ? !mqtt.policy().allowsEmergency(ble_scan.jobMac(), millis())
            : !mqtt.policy().allows(ble_scan.jobMac(), millis())))
          mqtt.rejectVibration("policy_revoked", ble_scan.vibrateAcks());
        else mqtt.finishVibration(false, ble_scan.vibrateAcks());
      } else if (ble_scan.wasDiagnosticProbe()) {
        mqtt.finishDiagnosticProbe(ble_scan);
      }
      ble_scan.clearJob();
    } else {
      char act[16] = {0};
      char cmac[20] = {0};
      bool emergency = false;
      uint8_t repeats = 1;
      uint8_t completed_pulses = 0;
      roztash::DiagnosticCommand diagnostic;
      if (mqtt.diagnosticActive()) {
        // A diagnostic scan holds the next idle slot; no new GATT job may start.
      } else if (mqtt.takeDiagnostic(diagnostic)) {
        const bool started = diagnostic.action == roztash::DiagnosticAction::Scan
            ? ble_scan.startDiagnosticScan() : ble_scan.startDiagnosticProbe(diagnostic.mac);
        if (!started)
          mqtt.rejectActiveDiagnostic(diagnostic.action == roztash::DiagnosticAction::Scan
              ? "diagnostic_scan_unavailable" : "diagnostic_sighting_not_fresh_or_busy");
      } else if (mqtt.takeCommand(act, sizeof act, cmac, sizeof cmac, &emergency,
                           &repeats, &completed_pulses)) {
        if (strcmp(act, "vibrate") == 0) {
          if (!ble_scan.startVibrate(cmac, emergency, repeats, completed_pulses))
            mqtt.rejectVibration("off_duty_unseen_or_busy");
        } else mqtt.publishEvent("cmd_unknown", cmac, act);
      }
    }
  }

  // B2) manual HR/SpO2 lane: its own connection, runs beside the scheduled scan.
  if (ble_manual.jobFinished()) {
    finishManualJob();
    ble_manual.clearJob();
  } else if (!ble_manual.healthBusy()) {
    char cmac[20] = {0};
    char request_id[65] = {0};
    bool vitals = false;
    if (mqtt.takeManualMeasure(cmac, sizeof cmac, &vitals, request_id, sizeof request_id)) {
      if (bandHeldByAny(cmac)) {
        Serial.printf("[manual] rejected %s: band busy with scheduled job\n", cmac);
        mqtt.finishManualMeasure("measure_reject", "band_busy_scheduled");
      } else if (!ble_manual.startHealth(cmac, vitals, request_id)) {
        mqtt.finishManualMeasure("measure_fail", "job_could_not_start");
      } else {
        Serial.printf("[manual] job started: %s request=%s vitals=%d\n", cmac, request_id,
                      (int)vitals);
        mqtt.manualMeasureStarted();
      }
    }
  }

  // C) immediate status on connect/policy change, then every 60 seconds.
  if (mqtt.takeStatusRequest() || now - last_status_ms >= 60000) {
    last_status_ms = now;
    if (dht_valid) mqtt.setSensorReading(true, dht_temperature, dht_humidity);
    mqtt.setGasDetected(readGasDetected());
    mqtt.publishStatus(kFwVersion, ETH.localIP().toString().c_str(),
                       ble_scan.sightingCount(), ble_scan.advCount());
    if (!ota_confirmed && mqtt.online()) {
      roztash::otaConfirm();
      ota_confirmed = true;
    }
  }

  esp_task_wdt_reset();
  delay(10);
}