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
#include <time.h>
#include <math.h>
#include <DHT.h>

#include "ble_central.h"
#include "config.h"
#include "mqtt_link.h"
#include "discovery.h"
#include "broker_discovery_retry.h"
#include "wifi_update.h"

const char* kFwVersion = "0.5.10-wifi-update";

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
static BleCentral ble;
static BleCentral ble_manual;  // manual HR/SpO2 lane: own connection beside the scan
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

// Consume one assigned MAC, even when absent or a connection fails. Advancing
// by MAC snapshot avoids slot reuse/expiry making an employee repeat or vanish.
// A band is held by a lane from job start until its result is cleared.
static bool bandHeld(const BleCentral& lane, const char* mac) {
  return (lane.healthBusy() || lane.jobFinished()) && strcmp(lane.jobMac(), mac) == 0;
}

// Manual HR/SpO2 has priority over the scheduled health window. A scheduled
// job for another band stops at once and its band returns to the queue; the
// window resumes from that point when the manual measurement ends.
static bool scheduled_job_preempted = false;

static void pauseScheduledScan(const char* manual_mac) {
  health_schedule.pause();
  if (ble.healthBusy() && !ble.wasVibrate() && !ble.wasDiagnosticProbe()) {
    Serial.printf("[manual] scheduled scan paused for %s (band %s)\n", manual_mac, ble.jobMac());
    mqtt.publishEvent("scan_paused", ble.jobMac(), "manual_measure");
    ble.abortHealthForPreempt();
    scheduled_job_preempted = true;
  } else {
    Serial.printf("[manual] scheduled scan paused for %s\n", manual_mac);
    mqtt.publishEvent("scan_paused", "", "manual_measure");
  }
}

static void resumeScheduledScan() {
  if (!health_schedule.paused()) return;
  health_schedule.resume();
  Serial.println("[manual] scheduled scan resumed");
  mqtt.publishEvent("scan_resumed", "", "manual_done");
}

// Scheduled-round attempts (main loop only). Each band gets up to
// `policy.measure_attempts` attempts in a round (تنظیم از برنامه، پیش‌فرض ۲).
// A failed attempt below the limit is retried at once; the last failed attempt
// is final and moves the band to the front of the next round.
static roztash::PolicyMac health_retry_mac{};
static bool health_retry_pending = false;
static uint8_t health_retry_attempt = 2;  // شمارهٔ تلاش بعدیِ در انتظار
static roztash::PolicyMac health_job_mac {};
static uint8_t health_job_attempt = 0;  // 0 = the running job is not a round attempt
static uint32_t health_job_round = 0;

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
  const uint32_t limit = mqtt.policy().policy().measure_attempts;
  const uint8_t max_attempts = (limit < 1) ? 1 : (limit > roztash::kMaxMeasureAttempts)
                                 ? uint8_t(roztash::kMaxMeasureAttempts) : uint8_t(limit);
  if (attempt < max_attempts && health_schedule.active()) {
    health_retry_mac = mac;
    health_retry_pending = true;
    health_retry_attempt = uint8_t(attempt + 1);
    Serial.printf("[round %lu] attempt %u failed (%s); retrying (%u/%u)\n",
                  (unsigned long)round, (unsigned)attempt, reason,
                  (unsigned)health_retry_attempt, (unsigned)max_attempts);
    return;
  }
  health_schedule.markFailed(mac);
  mqtt.publishEvent("measure_fail", mac.data(), reason);
  Serial.printf("[round %lu] attempt %u failed (%s); band carried to next round\n",
                (unsigned long)round, (unsigned)attempt, reason);
}

static void pickNextBand() {
  if (health_schedule.paused()) return;  // manual measurement holds the round
  const uint32_t now = millis();
  const uint32_t round = health_schedule.generation();
  roztash::PolicyMac mac{};
  uint8_t attempt = 1;
  if (health_retry_pending) {
    mac = health_retry_mac;
    health_retry_pending = false;
    attempt = health_retry_attempt > 1 ? health_retry_attempt : 2;
    health_retry_attempt = 2;
  } else if (!health_schedule.next(mqtt.policy(), now, mac)) {
    return;
  }
  if (bandHeld(ble_manual, mac.data())) {
    scheduledAttemptFailed(mac, round, attempt, "band_busy_manual");
    return;
  }
  if (!ble.hasFreshSighting(mac.data(), now)) {
    // Absent band: not an attempt. It goes first next round.
    mqtt.publishEvent("measure_unavailable", mac.data(), "no fresh advertisement within 60s");
    health_schedule.markFailed(mac);
    return;
  }
  const bool vitals = (round % kVitalsEveryN) == 0;
  if (!ble.startHealth(mac.data(), vitals)) {
    scheduledAttemptFailed(mac, round, attempt, "job_could_not_start");
    return;
  }
  mqtt.publishEvent("scan_started", mac.data(), "");
  health_job_mac = mac;
  health_job_attempt = attempt;
  health_job_round = round;
  Serial.printf("[round %lu] attempt %u started\n", (unsigned long)round, (unsigned)attempt);
}

// Result of a finished scheduled attempt: ok, or a failure with retry rules.
static void reportScheduledAttempt(const BleCentral& job) {
  if (job.state() == BleCentral::JobState::Done) {
    health_schedule.markOk(health_job_mac, millis());
    mqtt.publishMeasureAttempt(health_job_mac.data(), health_job_round, health_job_attempt,
                               "ok", "");
    Serial.printf("[round %lu] attempt %u ok\n", (unsigned long)health_job_round,
                  (unsigned)health_job_attempt);
    return;
  }
  scheduledAttemptFailed(health_job_mac, health_job_round, health_job_attempt,
                         failReasonText(job.failure()));
}

// خواندن سنسور DHT11.
//
// DHT11 برای دو خوانش پیاپی حداقل ۲ ثانیه فاصله می‌خواهد. حلقهٔ اصلی هر
// ۲ ثانیه یک خوانش تازه می‌گیرد (مستقل از پنجرهٔ سلامت ۱۰ دقیقه‌ای).
// اگر درخواستی زودتر از ۲ ثانیه بعد از خوانش قبلی برسد، به‌جای خواندن
// ناموفق آخرین مقدار معتبر (حداکثر ۲ ثانیه کهنه) دوباره به‌کار می‌رود.
//
// خروجی:
//   0 = هیچ مقدار قابل استفاده‌ای در دست نیست
//   1 = نمونهٔ تازه خوانده شد
//   2 = آخرین نمونهٔ معتبر کمتر از ۲ ثانیه پیش خوانده شده بود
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
  esp_task_wdt_reconfigure(&twdt);  // core 3.x: reconfigure instead of init
  esp_task_wdt_add(NULL);
}

static void normalBegin() {
  ble.begin(cfg.scan_interval_ms, cfg.scan_window_ms,
            (uint32_t)cfg.measure_timeout_s * 1000UL);
  ble.linkManual(&ble_manual);
  ble_manual.beginManual((uint32_t)cfg.measure_timeout_s * 1000UL);

  // سنسور دما و رطوبت DHT11 — پین داده با مقاومت بالاکش (pull-up) بیرونی
  // ۴٫۷ کیلواهم به ۳٫۳ ولت. کتابخانه خودش پین را ورودی می‌کند.
  dht.begin();
  pinMode(GAS_DO_PIN, INPUT);
  pinMode(ALARM_RELAY_PIN, OUTPUT);
  setAlarmRelay(false);  // آژیر خاموش از ابتدا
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

  mqtt.begin(cfg, ble, health_schedule);  // W5500 DHCP, then leased BLE policy
  wifi_update.begin(cfg.gw_id, kFwVersion, wifiUpdateEvent, wifiStatusJson);
  normalBegin();
  Serial.println("[gw] ready");
}

// Reason of a failed manual job: the exact stage that stopped it (connect, subscribe,
// write, timeout or policy), so the app can say what to check instead of one generic text.
static const char* manualFailDetail(const BleCentral& lane) {
  switch (lane.failure()) {
    case BleCentral::Fail::Connect: return "manual_connect_failed";
    case BleCentral::Fail::Subscribe: return "manual_subscribe_failed";
    case BleCentral::Fail::Write: return "manual_write_failed";
    case BleCentral::Fail::Timeout: return "manual_timeout";
    case BleCentral::Fail::Policy: return "policy_revoked";
    default: return "health_job_failed";
  }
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
        ? manualFailDetail(ble_manual) : (ble_manual.validHrSampleCount() == 0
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
  const uint32_t now = millis();
  const auto* active_diagnostic = mqtt.activeDiagnostic();
  if (active_diagnostic &&
      active_diagnostic->action == roztash::DiagnosticAction::Scan &&
      ble.diagnosticScanFinished()) {
    mqtt.finishDiagnosticScan(ble);
    ble.clearDiagnosticScanFinished();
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

  // Discover the HSE broker only after W5500 has link and a DHCP lease.
  if (network_ready && (discovery.active() || broker_retry.due(now))) {
    resolveMqttHost();
  }

  // BLE control task enforces lease expiry even during network calls.

  // A) presence batch every 10 s
  if (now - last_presence_ms >= 10000) {
    last_presence_ms = now;
    ble.pruneStale(now, 60000);
    mqtt.publishPresence(ble);
  }

  // B0) دما و رطوبت: خوانش هر ۲ ثانیه، مستقل از پنجرهٔ سلامت. اگر مقدار
  // عوض شود، status فوری می‌رود تا برنامه زود به‌روز شود.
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

  // B) sequential health windows. No catch-up overlap when a cycle overruns.
  // در حالت آپدیت وای‌فای، دور سلامت جدید باز نمی‌شود تا نوشتن فلش با GATT تداخل نکند.
  if (!ble.healthBusy() && !ble.jobFinished() && !mqtt.diagnosticActive() &&
      !wifi_update.active() &&
      health_schedule.openIfDue(mqtt.policy(), millis())) {
    // دما و رطوبت دقیقاً با هر پنجرهٔ سلامت برداشته می‌شود — همان بازهٔ
    // زمانیِ ضربان قلب و اکسیژن خون. دلیل: پنجرهٔ سلامت تنها ریتم پایدار
    // سیستم است و خواندن سنسور در آن، داده را بدون هزینهٔ زمانی اضافه
    // هم‌زمان با چرخهٔ HR/SpO2 می‌فرستد.
    const int dht_state = readDht(now);
    if (dht_state != 0) mqtt.setSensorReading(true, dht_temperature, dht_humidity);
    else if (!dht_valid) mqtt.setSensorReading(false, 0.0f, 0.0f);
    mqtt.requestStatusPublish();
    Serial.printf("[gw] health round %lu open\n", (unsigned long)health_schedule.generation());
  }
  // فرمان دستی دما/رطوبت مستقل از GATT اجرا می‌شود — خواندن سنسور
  // محلی است و نباید منتظر آزاد شدن اتصال مچ‌بند بماند.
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
  // فرمان آژیر (رله) — مستقل از GATT، مانند فرمان دما.
  bool alarm_on = false;
  if (mqtt.takeAlarm(alarm_on)) {
    setAlarmRelay(alarm_on);
    mqtt.setAlarmState(alarm_on);
    mqtt.publishEvent(alarm_on ? "alarm_on" : "alarm_off", "", "");
  }

  // A retry only makes sense inside the round that scheduled it.
  if (!health_schedule.active()) {
    health_retry_pending = false;
    health_retry_attempt = 2;
  }
  if (!ble.healthBusy()) {
    if (ble.jobFinished()) {
      if (ble.wasVibrate()) {
        if (ble.vibrated()) mqtt.finishVibration(true, ble.vibrateAcks());
        else if (ble.jobRevoked() || (ble.wasVibrateEmergency()
            ? !mqtt.policy().allowsEmergency(ble.jobMac(), millis())
            : !mqtt.policy().allows(ble.jobMac(), millis())))
          mqtt.rejectVibration("policy_revoked", ble.vibrateAcks());
        else mqtt.finishVibration(false, ble.vibrateAcks());
      } else if (ble.wasDiagnosticProbe()) {
        mqtt.finishDiagnosticProbe(ble);
      } else if (ble.jobRevoked() || !mqtt.policy().allows(ble.jobMac(), millis())) {
        // Discard all results of revoked work; do not leak an off-duty sample.
        if (health_job_attempt)
          mqtt.publishMeasureAttempt(health_job_mac.data(), health_job_round,
                                     health_job_attempt, "lost", "policy_revoked");
      } else {
        mqtt.publishHealth(ble);
        mqtt.publishVitals(ble);
        if (health_job_attempt) reportScheduledAttempt(ble);
        else if (ble.state() == BleCentral::JobState::Failed)
          mqtt.publishEvent("measure_fail", ble.jobMac(), "");
        if (ble.state() != BleCentral::JobState::Failed && !ble.wearingOk())
          mqtt.publishEvent("wearing_error", ble.jobMac(), "");
      }
      if (scheduled_job_preempted) {
        health_schedule.rewindCurrent();
        scheduled_job_preempted = false;
        Serial.printf("[manual] band %s returns to the scheduled queue\n", ble.jobMac());
      }
      health_job_attempt = 0;
      ble.clearJob();
    } else {
      // Commands get a turn between jobs; never overlap a health connection.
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
            ? ble.startDiagnosticScan() : ble.startDiagnosticProbe(diagnostic.mac);
        if (!started)
          mqtt.rejectActiveDiagnostic(diagnostic.action == roztash::DiagnosticAction::Scan
              ? "diagnostic_scan_unavailable" : "diagnostic_sighting_not_fresh_or_busy");
      } else if (mqtt.takeCommand(act, sizeof act, cmac, sizeof cmac, &emergency,
                           &repeats, &completed_pulses)) {
        if (strcmp(act, "vibrate") == 0) {
          if (!ble.startVibrate(cmac, emergency, repeats, completed_pulses))
            mqtt.rejectVibration("off_duty_unseen_or_busy");
        } else mqtt.publishEvent("cmd_unknown", cmac, act);
      } else if (health_schedule.active()) pickNextBand();
    }
  }

  // B2) manual HR/SpO2 lane: its own connection, runs beside the scheduled scan.
  if (ble_manual.jobFinished()) {
    finishManualJob();
    ble_manual.clearJob();
    resumeScheduledScan();
  } else if (!ble_manual.healthBusy()) {
    char cmac[20] = {0};
    char request_id[65] = {0};
    bool vitals = false;
    if (mqtt.takeManualMeasure(cmac, sizeof cmac, &vitals, request_id, sizeof request_id)) {
      if (bandHeld(ble, cmac)) {
        Serial.printf("[manual] rejected %s: band busy with scheduled job\n", cmac);
        mqtt.finishManualMeasure("measure_reject", "band_busy_scheduled");
      } else if (!ble_manual.startHealth(cmac, vitals, request_id)) {
        mqtt.finishManualMeasure("measure_fail", "job_could_not_start");
      } else {
        pauseScheduledScan(cmac);
        Serial.printf("[manual] job started: %s request=%s vitals=%d\n", cmac, request_id,
                      (int)vitals);
        mqtt.manualMeasureStarted();
        mqtt.publishEvent("scan_started", cmac, "");
      }
    }
  }

  // C) immediate status on connect/policy change, then every 60 seconds.
  if (mqtt.takeStatusRequest() || now - last_status_ms >= 60000) {
    last_status_ms = now;
    // تازه‌سازی خوانش سنسور در ضربان ۶۰ ثانیه‌ای هم — اگر پنجرهٔ سلامت
    // رویداد نداده باشد، باز هم دما و رطوبت معتبر در status می‌رود.
    if (dht_valid) mqtt.setSensorReading(true, dht_temperature, dht_humidity);
    mqtt.setGasDetected(readGasDetected());
    mqtt.publishStatus(kFwVersion, ETH.localIP().toString().c_str(),
                       ble.sightingCount(), ble.advCount());
    if (!ota_confirmed && mqtt.online()) {
      roztash::otaConfirm();
      ota_confirmed = true;
    }
  }

  esp_task_wdt_reset();
  delay(10);
}
