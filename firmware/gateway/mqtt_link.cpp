#include "mqtt_link.h"

#include <ArduinoJson.h>
#include <ETH.h>
#include <LittleFS.h>
#include <SPI.h>
#include <math.h>

#include "network_config.h"
#include "scan_policy_json.h"

static const char* kQueuePath = "/queue.jsonl";
static const size_t kQueueMaxBytes = 32 * 1024;  // drop oldest wholesale when full
static bool ethernet_started = false;

static void onNetworkEvent(arduino_event_id_t event) {
  switch (event) {
    case ARDUINO_EVENT_ETH_START:
      ETH.setHostname("roztash-gateway");
      Serial.println("[eth] W5500 started; waiting for link and DHCP");
      break;
    case ARDUINO_EVENT_ETH_CONNECTED:
      Serial.println("[eth] cable link up; DHCP address pending");
      break;
    case ARDUINO_EVENT_ETH_GOT_IP:
      Serial.printf("[eth] DHCP IP: %s  mask: %s  gateway: %s\n",
                    ETH.localIP().toString().c_str(),
                    ETH.subnetMask().toString().c_str(),
                    ETH.gatewayIP().toString().c_str());
      break;
    case ARDUINO_EVENT_ETH_LOST_IP:
      Serial.println("[eth] DHCP address lost");
      break;
    case ARDUINO_EVENT_ETH_DISCONNECTED:
      Serial.println("[eth] cable disconnected");
      break;
    case ARDUINO_EVENT_ETH_STOP:
      Serial.println("[eth] stopped");
      break;
    default:
      break;
  }
}

static bool startEthernet() {
  if (ethernet_started) return true;
  Network.onEvent(onNetworkEvent);
  SPI.begin(roztash::kW5500Sck, roztash::kW5500Miso,
            roztash::kW5500Mosi, roztash::kW5500Cs);
  ETH.setPollPeriod(25);  // W5500 INT is not connected.
  ethernet_started = ETH.begin(ETH_PHY_W5500, 1, roztash::kW5500Cs,
                               roztash::kW5500Irq, roztash::kW5500Rst,
                               SPI, roztash::kW5500SpiMhz);
  Serial.printf("[eth] ETH.begin: %s\n", ethernet_started ? "OK" : "FAILED");
  return ethernet_started;
}

static const char* failName(BleCentral::Fail f) {
  switch (f) {
    case BleCentral::Fail::None: return "none";
    case BleCentral::Fail::Connect: return "connect";
    case BleCentral::Fail::Subscribe: return "subscribe";
    case BleCentral::Fail::Write: return "write";
    case BleCentral::Fail::Timeout: return "timeout";
    case BleCentral::Fail::Policy: return "policy";
  }
  return "?";
}

static constexpr size_t kPresenceSamples = 64;  // RSSI samples per presence batch

// Reason codes for /health and the app alert list. Only the codes that the
// firmware can tell apart today are set; the rest need new hooks in ble_central.
static const char* reasonName(BleCentral::Fail f, bool wearing) {
  switch (f) {
    case BleCentral::Fail::None: return wearing ? "none" : "not_worn";
    case BleCentral::Fail::Connect: return "connect_failed";
    case BleCentral::Fail::Timeout: return "measure_timeout";
    case BleCentral::Fail::Policy: return "policy_blocked";
    case BleCentral::Fail::Subscribe:
    case BleCentral::Fail::Write: return "unknown";
  }
  return "unknown";
}

void MqttLink::begin(const GatewayConfig& cfg, BleCentral& ble, roztash::HealthSchedule& schedule) {
  ble_ = &ble;
  schedule_ = &schedule;
  cfg_ = cfg;
  snprintf(base_, sizeof base_, "roztash/%s", cfg_.gw_id);

  startEthernet();

  mqtt_.setServer(cfg_.mqtt_host, cfg_.mqtt_port);
  buffer_ready_ = mqtt_.setBufferSize(16384);  // both 256-MAC arrays plus envelope
  mqtt_.setSocketTimeout(2);
  if (!buffer_ready_) Serial.println("[mqtt] scan_policy_error: buffer allocation failed");

  // Remote commands (roztash/<gw>/cmd). The callback runs inside mqtt_.loop()
  // (single task) — parsing here and handing over via takeCommand() is safe.
  mqtt_.setCallback([this](char* topic, uint8_t* payload, unsigned int len) {
    char expected[64];
    snprintf(expected, sizeof expected, "%s/scan-policy", base_);
    if (strcmp(topic, expected) == 0) {
      if (net_.guard.retained()) {
        revokePolicy();
        publishEvent("scan_policy_error", "", "retained_policy_rejected");
      } else receivePolicy(payload, len);
      return;
    }
    snprintf(expected, sizeof expected, "%s/settings", base_);
    if (strcmp(topic, expected) == 0) {
      receiveSettings(payload, len);
      return;
    }
    snprintf(expected, sizeof expected, "%s/assign", base_);
    if (strcmp(topic, expected) == 0) {
      if (net_.guard.retained()) publishEvent("assign_error", "", "retained_assignment_rejected");
      else receiveAssignment(payload, len);
      return;
    }
    snprintf(expected, sizeof expected, "%s/cmd", base_);
    if (strcmp(topic, expected) != 0) return;

    if (roztash::isDiagnosticAction(reinterpret_cast<const char*>(payload), len)) {
      const bool retained = net_.guard.retained();
      roztash::DiagnosticCommand command;
      const char* error = nullptr;
      if (!roztash::parseDiagnosticCommand(reinterpret_cast<const char*>(payload), len,
                                           command, error)) {
        publishDiagnosticReject(command, error);
        return;
      }
      if (retained) {
        publishDiagnosticReject(command, "retained_command_rejected");
        return;
      }
      switch (diagnostics_.offer(command, millis())) {
        case roztash::DiagnosticOffer::Accepted: {
          const char* unavailable = nullptr;
          if (ble_->healthBusy() || ble_->jobFinished()) unavailable = "gatt_busy";
          else if (command.action == roztash::DiagnosticAction::Probe &&
                   !ble_->hasFreshDiagnosticSighting(command.mac, millis()))
            unavailable = "diagnostic_sighting_not_fresh";
          if (unavailable) {
            roztash::DiagnosticCommand cancelled;
            diagnostics_.cancelPending(cancelled);
            publishDiagnosticReject(command, unavailable);
          }
          break;
        }
        case roztash::DiagnosticOffer::Duplicate:
          publishDiagnosticReject(command, "duplicate_request");
          break;
        case roztash::DiagnosticOffer::Conflict:
          publishDiagnosticReject(command, "request_id_conflict");
          break;
        case roztash::DiagnosticOffer::Busy:
          publishDiagnosticReject(command, "diagnostic_busy");
          break;
      }
      return;
    }

    if (roztash::isManualMeasureAction(reinterpret_cast<const char*>(payload), len)) {
      const bool retained = net_.guard.retained();
      roztash::ManualMeasureCommand command;
      const char* error = nullptr;
      if (!roztash::parseManualMeasureCommand(reinterpret_cast<const char*>(payload), len,
                                              command, error)) {
        publishManualEvent("measure_reject", command, error);
        return;
      }
      if (retained) {
        publishManualEvent("measure_reject", command, "retained_command_rejected");
        return;
      }
      const uint32_t now = millis();
      // The band sighting is checked when the job starts: it may advertise a moment later.
      if (!policy_.allowsHealth(command.mac, now)) {
        publishManualEvent("measure_reject", command, "off_duty_unseen_or_policy");
        return;
      }
      switch (manual_measurements_.offer(command, now)) {
        case roztash::ManualMeasureOffer::Accepted:
          status_pending_ = true;
          publishManualEvent("measure_queued", command, "");
          break;
        case roztash::ManualMeasureOffer::Duplicate:
          publishManualEvent("measure_queued", command, "duplicate_request");
          break;
        case roztash::ManualMeasureOffer::Conflict:
          publishManualEvent("measure_reject", command, "request_id_conflict");
          break;
        case roztash::ManualMeasureOffer::Busy:
          publishManualEvent("measure_reject", command, "manual_measure_queue_busy");
          break;
      }
      return;
    }

    if (roztash::isWifiUpdateAction(reinterpret_cast<const char*>(payload), len)) {
      roztash::WifiUpdateCommand command;
      const char* error = nullptr;
      if (!roztash::parseWifiUpdateCommand(reinterpret_cast<const char*>(payload), len,
                                           command, error)) {
        publishEvent("cmd_reject", "", error);
        return;
      }
      if (net_.guard.retained()) {
        publishEvent("cmd_reject", "", "retained_command_rejected");
        return;
      }
      wifi_update_cmd_ = command;
      wifi_update_pending_ = true;
      return;
    }

    if (roztash::isAlarmAction(reinterpret_cast<const char*>(payload), len)) {
      bool on = false;
      const char* error = nullptr;
      if (!roztash::parseAlarmCommand(reinterpret_cast<const char*>(payload), len, on, error)) {
        publishEvent("cmd_reject", "", error);
        return;
      }
      if (net_.guard.retained()) {
        publishEvent("cmd_reject", "", "retained_command_rejected");
        return;
      }
      alarm_want_on_ = on;
      alarm_pending_ = true;
      return;
    }

    if (roztash::isTempMeasureAction(reinterpret_cast<const char*>(payload), len)) {
      const bool retained = net_.guard.retained();
      roztash::TempMeasureCommand command;
      const char* error = nullptr;
      if (!roztash::parseTempMeasureCommand(reinterpret_cast<const char*>(payload), len,
                                            command, error)) {
        publishTempReject(command.request_id, error);
        return;
      }
      if (retained) {
        publishTempReject(command.request_id, "retained_command_rejected");
        return;
      }
      if (!temp_measures_.offer(command, millis())) {
        publishTempReject(command.request_id, "temp_measure_busy");
        return;
      }
      status_pending_ = true;
      return;
    }

    roztash::VibrationCommand command;
    const char* error = nullptr;
    if (!roztash::parseVibrationCommand(reinterpret_cast<const char*>(payload), len,
                                       command, error)) {
      publishEvent("cmd_reject", "", error);
      return;
    }
    if (net_.guard.retained()) {
      publishCommandEvent("cmd_reject", command, "retained_command_rejected");
      return;
    }
    if (command.emergency ? !policy_.allowsEmergency(command.mac, millis())
                          : !policy_.allows(command.mac, millis())) {
      publishCommandEvent("cmd_reject", command, "policy_revoked");
      return;
    }
    switch (vibration_commands_.offer(command, millis())) {
      case roztash::CommandOffer::Completed: {
        auto completed = command;
        completed.completed_pulses = vibration_commands_.completedPulses(command, millis());
        publishCommandEvent("vibrated", completed, "already_completed");
        break;
      }
      case roztash::CommandOffer::Conflict:
        publishCommandEvent("cmd_reject", command, "request_id_conflict"); break;
      case roztash::CommandOffer::Busy:
        publishCommandEvent("cmd_reject", command, "command_queue_busy"); break;
      case roztash::CommandOffer::Duplicate:
      case roztash::CommandOffer::Accepted:
        break;
    }
  });
}

void MqttLink::setBroker(const char* host, uint16_t port) {
  if (!host || !host[0]) return;
  if (std::strcmp(cfg_.mqtt_host, host) == 0 && cfg_.mqtt_port == port) return;
  revokePolicy();
  if (mqtt_.connected()) mqtt_.disconnect();
  strlcpy(cfg_.mqtt_host, host, sizeof cfg_.mqtt_host);
  cfg_.mqtt_port = port;
  mqtt_.setServer(cfg_.mqtt_host, cfg_.mqtt_port);
}

bool MqttLink::networkReady() const {
  return ethernet_started && ETH.linkUp() && ETH.hasIP();
}

// --- connection maintenance -------------------------------------------------
void MqttLink::poll() {
  const uint32_t now = millis();
  if (policy_.expire(now)) {
    revokePolicy();
    publishEvent("scan_policy_error", "", "lease_expired");
  }
  if (!networkReady() || !buffer_ready_) {
    revokePolicy();
    if (mqtt_.connected()) mqtt_.disconnect();
    return;
  }

  if (!mqtt_.connected()) {
    revokePolicy();  // reconnect never reuses an old policy or command
    if (now - last_mqtt_attempt_ms_ < 5000) return;
    last_mqtt_attempt_ms_ = now;

    char will_topic[48];
    snprintf(will_topic, sizeof will_topic, "%s/status", base_);
    const char* will_msg = "{\"online\":false}";
    net_.guard.reset();
    const bool ok = mqtt_.connect(cfg_.gw_id, nullptr, nullptr, will_topic, 1,
                                  true, will_msg);
    if (ok) {
      Serial.printf("[mqtt] connected to %s:%u\n", cfg_.mqtt_host,
                    (unsigned)cfg_.mqtt_port);
      char cmd_topic[48];
      snprintf(cmd_topic, sizeof cmd_topic, "%s/cmd", base_);
      mqtt_.subscribe(cmd_topic);
      char policy_topic[64];
      snprintf(policy_topic, sizeof policy_topic, "%s/scan-policy", base_);
      if (!mqtt_.subscribe(policy_topic)) publishEvent("scan_policy_error", "", "subscribe_failed");
      char settings_topic[64];
      snprintf(settings_topic, sizeof settings_topic, "%s/settings", base_);
      if (!mqtt_.subscribe(settings_topic)) publishEvent("settings_error", "", "subscribe_failed");
      char assign_topic[64];
      snprintf(assign_topic, sizeof assign_topic, "%s/assign", base_);
      if (!mqtt_.subscribe(assign_topic)) publishEvent("assign_error", "", "subscribe_failed");
      status_pending_ = true;  // discover gateway before waiting for the first policy
      flushQueue();
    }
    return;
  }

  mqtt_.loop();
  if (net_.guard.takeError()) {
    revokePolicy();
    publishEvent("scan_policy_error", "", "mqtt_packet_oversize_or_malformed");
  }
  if (!mqtt_.connected()) revokePolicy();
}

void MqttLink::revokePolicy() {
  cancelPendingCommand("policy_revoked");
  rejectPendingManualMeasure("policy_revoked");
  if (!policy_installed_) return;
  policy_installed_ = false;
  policy_.revoke();
  ble_->stopScanPolicy();
  schedule_->sync(policy_, millis());
  status_pending_ = true;
}

void MqttLink::receivePolicy(const uint8_t* payload, size_t len) {
  const uint32_t received = millis();
  if (!policy_.ready(received)) revokePolicy();
  const char* error = nullptr;
  if (!roztash::parseScanPolicy(reinterpret_cast<const char*>(payload), len, incoming_policy_, error)) {
    revokePolicy();
    publishEvent("scan_policy_error", "", error);
    return;
  }
  const auto& old = policy_.policy();
  const bool changed = !policy_.ready(received) || old.active_count != incoming_policy_.active_count ||
      old.health_count != incoming_policy_.health_count ||
      old.emergency_count != incoming_policy_.emergency_count ||
      old.health_interval_s != incoming_policy_.health_interval_s ||
      memcmp(old.active.data(), incoming_policy_.active.data(), incoming_policy_.active_count * sizeof(roztash::PolicyMac)) ||
      memcmp(old.health.data(), incoming_policy_.health.data(), incoming_policy_.health_count * sizeof(roztash::PolicyMac)) ||
      memcmp(old.emergency.data(), incoming_policy_.emergency.data(), incoming_policy_.emergency_count * sizeof(roztash::PolicyMac));
  policy_.apply(incoming_policy_, received);
  policy_installed_ = true;
  ble_->setScanPolicy(incoming_policy_, received);
  schedule_->sync(policy_, received);  // removes revoked entries without resetting progress
  const auto* pending = vibration_commands_.pending();
  if (pending && (pending->emergency ? !policy_.allowsEmergency(pending->mac, received)
                                     : !policy_.allows(pending->mac, received)))
    cancelPendingCommand("policy_revoked");
  const auto* manual = manual_measurements_.pendingCommand();
  if (manual && !policy_.allowsHealth(manual->mac, received))
    rejectPendingManualMeasure("policy_revoked");
  if (changed) status_pending_ = true;
  flushQueue();
}

// Consume-once read of the last received command (callback-set).
bool MqttLink::takeCommand(char* action, size_t action_cap, char* mac,
                           size_t mac_cap, bool* emergency, uint8_t* repeats,
                           uint8_t* completed_pulses) {
  roztash::VibrationCommand command;
  const auto result = vibration_commands_.take(millis(), command);
  if (result == roztash::CommandTake::None) return false;
  if (result == roztash::CommandTake::Expired) {
    publishCommandEvent("cmd_reject", command, "command_expired");
    return false;
  }
  if (command.emergency ? !policy_.allowsEmergency(command.mac, millis())
                        : !policy_.allows(command.mac, millis())) {
    rejectVibration("policy_revoked");
    return false;
  }
  strlcpy(action, "vibrate", action_cap);
  strlcpy(mac, command.mac, mac_cap);
  if (emergency) *emergency = command.emergency;
  if (repeats) *repeats = command.repeats;
  if (completed_pulses) *completed_pulses = command.completed_pulses;
  return true;
}

bool MqttLink::takeManualMeasure(char* mac, size_t mac_cap, bool* vitals,
                                 char* request_id, size_t request_id_cap) {
  // A queued request waits, until its TTL, for the band's first fresh advertisement.
  const auto* waiting = manual_measurements_.pendingCommand();
  if (waiting && !waiting->expired(millis()) && !ble_->hasFreshSighting(waiting->mac, millis()))
    return false;
  roztash::ManualMeasureCommand command;
  const auto result = manual_measurements_.take(millis(), command);
  if (result == roztash::ManualMeasureTake::None) return false;
  if (result == roztash::ManualMeasureTake::Expired) {
    publishManualEvent("measure_reject", command, "command_expired");
    return false;
  }
  if (!policy_.allowsHealth(command.mac, millis()) ||
      !ble_->hasFreshSighting(command.mac, millis())) {
    publishManualEvent("measure_reject", command, "off_duty_unseen_or_policy");
    manual_measurements_.cancelActive(command);
    return false;
  }
  strlcpy(mac, command.mac, mac_cap);
  strlcpy(request_id, command.request_id, request_id_cap);
  if (vitals) *vitals = command.vitals;
  return true;
}

void MqttLink::manualMeasureStarted() {
  const auto* command = manual_measurements_.activeCommand();
  if (command) publishManualEvent("measure_started", *command, "");
}

void MqttLink::finishManualMeasure(const char* type, const char* detail) {
  const auto* command = manual_measurements_.activeCommand();
  if (!command) return;
  const roztash::ManualMeasureCommand result = *command;
  publishManualEvent(type, result, detail);
  manual_measurements_.finish(millis());
}

void MqttLink::rejectPendingManualMeasure(const char* detail) {
  roztash::ManualMeasureCommand command;
  if (manual_measurements_.cancelPending(command))
    publishManualEvent("measure_reject", command, detail);
}

bool MqttLink::takeDiagnostic(roztash::DiagnosticCommand& command) {
  const auto result = diagnostics_.take(millis(), command);
  if (result == roztash::DiagnosticTake::None) return false;
  if (result == roztash::DiagnosticTake::Expired) {
    publishDiagnosticReject(command, "command_expired");
    return false;
  }
  if (command.action == roztash::DiagnosticAction::Probe &&
      !ble_->hasFreshDiagnosticSighting(command.mac, millis())) {
    publishDiagnosticReject(command, "diagnostic_sighting_not_fresh");
    diagnostics_.finish(millis());
    return false;
  }
  return true;
}

bool MqttLink::takeAlarm(bool& on) {
  if (!alarm_pending_) return false;
  alarm_pending_ = false;
  on = alarm_want_on_;
  return true;
}

bool MqttLink::takeWifiUpdate(roztash::WifiUpdateCommand& out) {
  if (!wifi_update_pending_) return false;
  wifi_update_pending_ = false;
  out = wifi_update_cmd_;
  wifi_update_cmd_ = roztash::WifiUpdateCommand{};
  return true;
}

void MqttLink::setAlarmState(bool on) { alarm_on_ = on; status_pending_ = true; }

void MqttLink::setGasDetected(bool detected) { gas_detected_ = detected; }

bool MqttLink::takeTempMeasure(roztash::TempMeasureCommand& command) {
  return temp_measures_.take(millis(), command);
}

void MqttLink::finishTempMeasure() {
  temp_measures_.finish();
}

void MqttLink::publishTempReading(const char* request_id, float temperature,
                                  float humidity) {
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["request_id"] = request_id;
  doc["temperature"] = roundf(temperature * 10.0f) / 10.0f;
  doc["humidity"] = roundf(humidity * 10.0f) / 10.0f;
  String output;
  serializeJson(doc, output);
  char topic[56];
  snprintf(topic, sizeof topic, "%s/temp", base_);
  send(topic, output.c_str(), false, false);
}

void MqttLink::publishTempReject(const char* request_id, const char* detail) {
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["request_id"] = request_id;
  doc["error"] = detail ? detail : "temp_measure_failed";
  String output;
  serializeJson(doc, output);
  char topic[56];
  snprintf(topic, sizeof topic, "%s/temp", base_);
  send(topic, output.c_str(), false, false);
}

void MqttLink::publishDiagnosticReject(const roztash::DiagnosticCommand& command,
                                       const char* detail) {
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["type"] = command.action == roztash::DiagnosticAction::Probe
      ? "probe_reject" : "scan_reject";
  doc["request_id"] = command.request_id;
  if (command.action == roztash::DiagnosticAction::Probe) doc["mac"] = command.mac;
  if (detail && detail[0]) doc["detail"] = detail;
  String output;
  serializeJson(doc, output);
  char topic[56];
  snprintf(topic, sizeof topic, "%s/diagnostic", base_);
  send(topic, output.c_str(), false, false);
}

void MqttLink::finishDiagnosticScan(const BleCentral& ble) {
  const auto* active = diagnostics_.activeCommand();
  if (!active || active->action != roztash::DiagnosticAction::Scan) return;
  const roztash::DiagnosticCommand command = *active;
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["type"] = "scan_done";
  doc["request_id"] = command.request_id;
  JsonArray devices = doc["devices"].to<JsonArray>();
  int count = 0;
  for (int i = 0; i < BleCentral::kMaxDiagnosticDevices; ++i) {
    BleCentral::Sighting sighting;
    if (!ble.getDiagnosticSlot(i, sighting) || !sighting.used) continue;
    JsonObject item = devices.add<JsonObject>();
    item["mac"] = sighting.mac;
    item["rssi"] = sighting.rssi;
    ++count;
  }
  doc["n"] = count;
  String output;
  serializeJson(doc, output);
  char topic[56];
  snprintf(topic, sizeof topic, "%s/diagnostic", base_);
  send(topic, output.c_str(), false, false);
  diagnostics_.finish(millis());
}

void MqttLink::finishDiagnosticProbe(const BleCentral& ble) {
  const auto* active = diagnostics_.activeCommand();
  if (!active || active->action != roztash::DiagnosticAction::Probe) return;
  const roztash::DiagnosticCommand command = *active;
  const bool connected = ble.state() == BleCentral::JobState::Done;
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["type"] = connected ? "probe_done" : "probe_reject";
  doc["request_id"] = command.request_id;
  doc["mac"] = command.mac;
  doc["connected"] = connected;
  if (connected && ble.vitals().battery_ok) doc["battery"] = ble.vitals().battery;
  if (!connected) doc["detail"] = failName(ble.failure());
  else if (!ble.vitals().battery_ok) doc["detail"] = "battery_unavailable";
  String output;
  serializeJson(doc, output);
  char topic[56];
  snprintf(topic, sizeof topic, "%s/diagnostic", base_);
  send(topic, output.c_str(), false, false);
  diagnostics_.finish(millis());
}

void MqttLink::rejectActiveDiagnostic(const char* detail) {
  const auto* active = diagnostics_.activeCommand();
  if (!active) return;
  const roztash::DiagnosticCommand command = *active;
  publishDiagnosticReject(command, detail);
  diagnostics_.finish(millis());
}

void MqttLink::publishCommandEvent(const char* type, const roztash::VibrationCommand& command,
                                  const char* detail) {
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["type"] = type;
  doc["mac"] = command.mac;
  if (command.tracked()) {
    doc["request_id"] = command.request_id;
    doc["reason"] = command.reason;
    doc["repeats"] = command.repeats;
    doc["completed_pulses"] = command.completed_pulses;
  }
  if (detail && detail[0]) doc["detail"] = detail;
  String output;
  serializeJson(doc, output);
  char topic[48];
  snprintf(topic, sizeof topic, "%s/event", base_);
  send(topic, output.c_str(), false, true);
}

void MqttLink::publishManualEvent(const char* type,
                                  const roztash::ManualMeasureCommand& command,
                                  const char* detail) {
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["type"] = type;
  doc["reason"] = "manual_measure";
  doc["request_id"] = command.request_id;
  doc["mac"] = command.mac;
  if (detail && detail[0]) doc["detail"] = detail;
  String output;
  serializeJson(doc, output);
  char topic[48];
  snprintf(topic, sizeof topic, "%s/event", base_);
  send(topic, output.c_str(), false, true);
}

void MqttLink::cancelPendingCommand(const char* detail) {
  roztash::VibrationCommand command;
  if (vibration_commands_.cancelPending(command)) publishCommandEvent("cmd_reject", command, detail);
}

void MqttLink::finishVibration(bool success, uint8_t completed_pulses, const char* detail) {
  const auto* command = vibration_commands_.active();
  if (!command) return;
  roztash::VibrationCommand result = *command;
  result.completed_pulses = completed_pulses;
  publishCommandEvent(success ? "vibrated" : "vibrate_fail", result, detail);
  vibration_commands_.finish(success, millis(), completed_pulses);
}

void MqttLink::rejectVibration(const char* detail, uint8_t completed_pulses) {
  const auto* command = vibration_commands_.active();
  if (!command) return;
  roztash::VibrationCommand result = *command;
  if (completed_pulses > result.completed_pulses) result.completed_pulses = completed_pulses;
  publishCommandEvent("cmd_reject", result, detail);
  vibration_commands_.finish(false, millis(), result.completed_pulses);
}

// --- publishing -------------------------------------------------------------
bool MqttLink::send(const char* topic, const char* payload, bool retained,
                    bool queue_if_offline) {
  if (mqtt_.connected() && mqtt_.publish(topic, payload, retained)) return true;
  return queue_if_offline && queueLine(topic, payload);
}

void MqttLink::setSensorReading(bool valid, float temperature, float humidity) {
  sensor_valid_ = valid;
  sensor_temperature_ = temperature;
  sensor_humidity_ = humidity;
}

bool MqttLink::sensorReading(float* temperature, float* humidity) const {
  if (!sensor_valid_) return false;
  if (temperature) *temperature = sensor_temperature_;
  if (humidity) *humidity = sensor_humidity_;
  return true;
}

void MqttLink::publishStatus(const char* fw, const char* ip,
                             int bands_seen, uint32_t adv_seen) {
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["zone"] = cfg_.zone;
  doc["fw"] = fw;
  doc["online"] = true;
  doc["ip"] = ip;
  doc["transport"] = "ethernet";
  doc["uptime_s"] = (uint32_t)(millis() / 1000UL);
  doc["bands_seen"] = bands_seen;
  doc["adv_seen"] = adv_seen;  // permitted advertisements only
  const bool scan_policy_ready = policy_.ready(millis()) && ble_->policyReady();
  doc["scan_policy_ready"] = scan_policy_ready;
  doc["scan_enabled"] = ble_->scanEnabled();
  doc["scan_reason"] = !scan_policy_ready ? "policy_unavailable_or_expired"
      : (policy_.policy().active_count == 0 && policy_.policy().emergency_count == 0
          ? "no_active_or_emergency_macs" : "policy_allows_scan");
  doc["health_schedule_enabled"] = scan_policy_ready && policy_.policy().health_count > 0;
  doc["active_count"] = policy_.policy().active_count;
  doc["health_count"] = policy_.policy().health_count;
  doc["emergency_count"] = policy_.policy().emergency_count;
  doc["manual_measurement"] = true;
  doc["manual_measure_pending"] = manual_measurements_.pending();
  doc["manual_measure_active"] = manual_measurements_.active();
  doc["health_interval_s"] = policy_.policy().health_interval_s;
  doc["health_job_active"] = ble_->monitoringJobActive();
  doc["vibration_request_id"] = true;
  doc["vibration_repeats"] = 10;
  doc["diagnostic_scan"] = true;
  doc["diagnostic_probe"] = true;
  doc["alarm_on"] = alarm_on_;
  doc["gas_detected"] = gas_detected_;
  // دما و رطوبت سنسور DHT11 — فقط وقتی خوانش معتبر داریم.
  if (sensor_valid_) {
    doc["temperature"] = roundf(sensor_temperature_ * 10.0f) / 10.0f;
    doc["humidity"] = roundf(sensor_humidity_ * 10.0f) / 10.0f;
    doc["temp_sensor"] = true;
  }
  String out;
  serializeJson(doc, out);
  char topic[48];
  snprintf(topic, sizeof topic, "%s/status", base_);
  send(topic, out.c_str(), true, false);
}

void MqttLink::publishPresence(BleCentral& ble) {
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["ts"] = (uint32_t)(millis() / 1000UL);
  JsonArray arr = doc["bands"].to<JsonArray>();
  int count = 0;
  if (ble.monitoringJobActive() && policy_.allows(ble.jobMac(), millis())) {
    doc["connected_mac"] = ble.jobMac();
    doc["advertising_gap"] = true;  // this band's location may be stale while connected
  }
  for (int i = 0; i < BleCentral::kMaxBands; ++i) {
    BleCentral::Sighting s;
    if (!ble.getSlot(i, s) || !s.used ||
        (!policy_.allows(s.mac, millis()) && !policy_.allowsEmergency(s.mac, millis()))) continue;
    const uint32_t age = uint32_t(millis() - s.seen_ms);
    if (age > roztash::kSightingFreshMs) continue;
    ++count;
    JsonObject o = arr.add<JsonObject>();
    o["mac"] = s.mac;
    o["rssi"] = s.rssi;
    o["age_ms"] = age;
  }
  doc["n"] = count;
  static BleCentral::RssiSample rssi_out[kPresenceSamples];
  uint32_t dropped = 0;
  const size_t taken = ble.drainRssi(rssi_out, kPresenceSamples, dropped);
  JsonArray samples = doc["samples"].to<JsonArray>();
  for (size_t i = 0; i < taken; ++i) {
    JsonObject o = samples.add<JsonObject>();
    o["mac"] = rssi_out[i].mac;
    o["rssi"] = rssi_out[i].rssi;
    o["age_ms"] = uint32_t(millis() - rssi_out[i].seen_ms);
  }
  doc["dropped"] = dropped;
  String out;
  serializeJson(doc, out);
  char topic[48];
  snprintf(topic, sizeof topic, "%s/presence", base_);
  send(topic, out.c_str(), false, false);  // presence is stale quickly: no queue
}

void MqttLink::receiveSettings(const uint8_t* payload, size_t len) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, len)) {
    publishEvent("settings_error", "", "parse_failed");
    return;
  }
  const int period_s = doc["rssi_period_s"] | 10;
  const int conn = doc["max_conn"] | (int)kBuildMaxConn;
  if (period_s < 1 || period_s > 600) {
    publishEvent("settings_error", "", "rssi_period_out_of_range");
    return;
  }
  if (conn < 1) {
    publishEvent("settings_error", "", "max_conn_out_of_range");
    return;
  }
  rssi_period_ms_ = uint32_t(period_s) * 1000UL;
  max_conn_req_ = conn > kBuildMaxConn ? kBuildMaxConn : (uint8_t)conn;
  char detail[96];
  snprintf(detail, sizeof detail, "period_s=%d requested=%d effective=%u build_cap=%u",
           period_s, conn, (unsigned)max_conn_req_, (unsigned)kBuildMaxConn);
  publishEvent("settings_applied", "", detail);
}

void MqttLink::receiveAssignment(const uint8_t* payload, size_t len) {
  const char* error = nullptr;
  if (!roztash::parseBandAssignment(reinterpret_cast<const char*>(payload), len,
                                    incoming_assignment_, error)) {
    publishEvent("assign_error", "", error);
    return;
  }
  schedule_->setAssignment(incoming_assignment_, millis());
  char detail[96];
  snprintf(detail, sizeof detail, "round=%lu count=%u valid_s=%lu",
           (unsigned long)incoming_assignment_.round, (unsigned)incoming_assignment_.count,
           (unsigned long)incoming_assignment_.valid_s);
  publishEvent("assign_applied", "", detail);
}

bool MqttLink::publishHealth(const BleCentral& ble) {
  if (!policy_.allowsHealth(ble.jobMac(), millis()) || ble.jobRevoked()) return false;
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["mac"] = ble.jobMac();
  if (ble.wasManualMeasure()) doc["request_id"] = ble.manualRequestId();
  doc["state"] = ble.state() == BleCentral::JobState::Done ? "done" : "failed";
  doc["fail"] = failName(ble.failure());
  doc["reason"] = reasonName(ble.failure(), ble.wearingOk());
  doc["wearing"] = ble.wearingOk();
  doc["ended"] = ble.ended();
  const uint8_t n = ble.sampleCount();
  const uint8_t* s = ble.samples();
  uint8_t valid[32] = {};
  uint32_t sum = 0;
  const uint8_t valid_count = roztash::filterHrSamples(s, n, valid, &sum);
  JsonArray bpm = doc["bpm"].to<JsonArray>();
  for (uint8_t i = 0; i < valid_count; ++i) bpm.add(valid[i]);
  doc["n"] = valid_count;
  doc["avg"] = valid_count ? (float)sum / valid_count : 0;
  String out;
  serializeJson(doc, out);
  char topic[48];
  snprintf(topic, sizeof topic, "%s/health", base_);
  const bool published = send(topic, out.c_str(), false, true);  // queue health when offline
  Serial.printf("[mqtt] health -> %s\n", out.c_str());
  return published;
}

// "C1C2:PAYLOAD" — one compact hex line per captured raw frame.
static void rawToHex(const BleCentral::RawFrame& f, char* out, size_t cap) {
  snprintf(out, cap, "%02X%02X:", f.c1, f.c2);
  size_t off = strlen(out);
  for (uint8_t i = 0; i < f.len && (off + 3) <= cap; ++i)
    off += snprintf(out + off, cap - off, "%02X", f.data[i]);
}

void MqttLink::publishVitals(const BleCentral& ble) {
  if (!policy_.allowsHealth(ble.jobMac(), millis()) || ble.jobRevoked()) return;
  const BleCentral::Vitals& v = ble.vitals();
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["mac"] = ble.jobMac();
  if (ble.wasManualMeasure()) doc["request_id"] = ble.manualRequestId();
  if (v.battery_ok) doc["battery"] = v.battery;
  if (v.dev_fw[0]) doc["dev_fw"] = v.dev_fw;
  if (v.dev_hw[0]) doc["dev_hw"] = v.dev_hw;
  if (v.dev_maker[0]) doc["dev_maker"] = v.dev_maker;
  doc["spo2_ack"] = v.spo2_ack;
  doc["hrv_ack"] = v.hrv_ack;
  if (v.steps_ok) doc["steps"] = v.steps;
  JsonArray spo2 = doc["spo2_raw"].to<JsonArray>();
  for (uint8_t i = 0; i < v.spo2_frames; ++i) {
    char hex[3 * BleCentral::kMaxRawLen + 4];
    rawToHex(v.spo2[i], hex, sizeof hex);
    spo2.add(hex);
  }
  JsonArray hrv = doc["hrv_raw"].to<JsonArray>();
  for (uint8_t i = 0; i < v.hrv_frames; ++i) {
    char hex[3 * BleCentral::kMaxRawLen + 4];
    rawToHex(v.hrv[i], hex, sizeof hex);
    hrv.add(hex);
  }
  String out;
  serializeJson(doc, out);
  char topic[48];
  snprintf(topic, sizeof topic, "%s/vitals", base_);
  send(topic, out.c_str(), false, true);  // queue vitals when offline
  Serial.printf("[mqtt] vitals -> %s\n", out.c_str());
}

void MqttLink::publishEvent(const char* type, const char* mac,
                            const char* detail) {
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["type"] = type;
  doc["mac"] = mac;
  if (detail && detail[0]) doc["detail"] = detail;
  String out;
  serializeJson(doc, out);
  char topic[48];
  snprintf(topic, sizeof topic, "%s/event", base_);
  send(topic, out.c_str(), false, true);
}

void MqttLink::publishMeasureAttempt(const char* mac, uint32_t round, uint8_t attempt,
                                     const char* result, const char* reason) {
  // Fields sit at the top level: the bridge reads attempt and result from the payload.
  JsonDocument doc;
  doc["gw"] = cfg_.gw_id;
  doc["type"] = "measure_attempt";
  doc["mac"] = mac;
  doc["round"] = round;
  doc["attempt"] = attempt;
  doc["result"] = result;
  if (reason && reason[0]) doc["reason"] = reason;
  String out;
  serializeJson(doc, out);
  char topic[48];
  snprintf(topic, sizeof topic, "%s/event", base_);
  send(topic, out.c_str(), false, true);
}

// --- offline queue ----------------------------------------------------------
bool MqttLink::queueLine(const char* topic, const char* payload) {
  // topic carries the base prefix; store only the suffix + payload as JSONL
  const char* suffix = topic + strlen(base_);
  File f = LittleFS.open(kQueuePath, "a");
  if (!f) return false;
  if ((size_t)f.size() > kQueueMaxBytes) {
    f.close();
    LittleFS.remove(kQueuePath);  // drop the whole backlog rather than grow
    f = LittleFS.open(kQueuePath, "a");
    if (!f) return false;
  }
  f.printf("{\"t\":\"%s\",\"p\":%s}\n", suffix, payload);
  const bool ok = f.getWriteError() == 0;
  f.close();
  return ok;
}

void MqttLink::flushQueue() {
  if (!policy_.ready(millis())) return;  // reconnect has no authority to replay band data
  File f = LittleFS.open(kQueuePath, "r");
  if (!f) return;
  if ((size_t)f.size() > kQueueMaxBytes) {
    f.close();
    LittleFS.remove(kQueuePath);
    return;
  }
  while (f.available()) {
    String line = f.readStringUntil('\n');
    if (line.isEmpty()) continue;
    JsonDocument doc;
    if (deserializeJson(doc, line)) continue;
    const char* mac = doc["p"]["mac"] | "";
    if (mac[0] && !policy_.allows(mac, millis())) continue;
    if (!mqtt_.connected()) break;
    char topic[48];
    snprintf(topic, sizeof topic, "%s%s", base_, (const char*)(doc["t"] | ""));
    doc["p"]["replayed"] = true;  // bridge must not label queued readings as current
    String payload;
    serializeJson(doc["p"], payload);
    mqtt_.publish(topic, payload.c_str());
  }
  f.close();
  LittleFS.remove(kQueuePath);
  Serial.println("[mqtt] offline queue flushed");
}
