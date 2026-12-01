#include "config.h"

#include <ArduinoJson.h>
#include <LittleFS.h>

static void copyStr(char* dst, size_t dst_len, const char* src) {
  if (!src) return;
  strlcpy(dst, src, dst_len);
}

static bool validGatewayId(const char* id) {
  if (!id || !id[0]) return false;
  for (size_t i = 0; id[i]; ++i) {
    const char ch = id[i];
    const bool alpha = ch >= 'a' && ch <= 'z';
    const bool digit = ch >= '0' && ch <= '9';
    if ((!alpha && !digit && ch != '-' && ch != '_' && ch != '.') ||
        (i == 0 && !alpha && !digit) || i >= 23) return false;
  }
  return true;
}

bool configLoad(GatewayConfig& cfg) {
  cfg = GatewayConfig{};
  if (!LittleFS.begin(true)) {
    Serial.println("[cfg] LittleFS mount failed");
    return false;
  }
  File f = LittleFS.open("/config.json", "r");
  if (!f) {
    Serial.println("[cfg] /config.json not found — provision this gateway in the app");
    return false;
  }

  JsonDocument doc;
  const DeserializationError err = deserializeJson(doc, f);
  f.close();
  if (err) {
    Serial.printf("[cfg] /config.json parse error (%s)\n", err.c_str());
    return false;
  }

  copyStr(cfg.gw_id, sizeof cfg.gw_id, doc["gw_id"] | "");
  copyStr(cfg.zone, sizeof cfg.zone, doc["zone"] | "");
  copyStr(cfg.mqtt_host, sizeof cfg.mqtt_host, doc["mqtt_host"] | "");
  cfg.mqtt_port = doc["mqtt_port"] | 1884;
  cfg.health_interval_s = doc["health_interval_s"] | 600;
  cfg.scan_interval_ms = doc["scan_interval_ms"] | 160;
  cfg.scan_window_ms = doc["scan_window_ms"] | 80;
  cfg.measure_timeout_s = doc["measure_timeout_s"] | 45;

  if (!validGatewayId(cfg.gw_id) || cfg.mqtt_port == 0) {
    Serial.println("[cfg] missing or invalid gateway identity/network settings");
    return false;
  }
  Serial.printf("[cfg] loaded: gw=%s zone=%s broker=%s:%u; Ethernet DHCP\n",
                cfg.gw_id, cfg.zone, cfg.mqtt_host, (unsigned)cfg.mqtt_port);
  return true;
}
