// gateway/config.h — runtime configuration stored as JSON on LittleFS.
// Device identity must be provisioned; only protocol timing/port values default.
#pragma once

#include <Arduino.h>

// Upper bound for simultaneous BLE connections in this build. The ESP32 BT libraries
// are rebuilt from ESP-IDF v5.5.5 with CONFIG_BT_NIMBLE_MAX_CONNECTIONS=10 and
// CONFIG_BT_CTRL_BLE_MAX_ACT=10 (see docs/gateway-provisioning.md). The app may
// request less, never more. Firmware still runs one measurement job at a time and
// keeps a 3-client warm pool, so this cap is not yet used for parallel connections.
constexpr uint8_t kBuildMaxConn = 10;

struct GatewayConfig {
  char gw_id[24] = "";
  char zone[40] = "";
  char mqtt_host[48] = "";
  uint16_t mqtt_port = 1884;
  uint16_t health_interval_s = 600;  // health-window period (10 min)
  uint16_t scan_interval_ms = 160;   // BLE scan duty cycle (WiFi coexistence)
  uint16_t scan_window_ms = 80;
  uint16_t measure_timeout_s = 45;   // per-band measurement cap
};

// Loads /config.json and rejects missing identity; MqttLink initializes Ethernet.
bool configLoad(GatewayConfig& cfg);
