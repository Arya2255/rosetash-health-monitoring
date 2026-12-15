// gateway/config.h — runtime configuration stored as JSON on LittleFS.
// Device identity must be provisioned; only protocol timing/port values default.
#pragma once

#include <Arduino.h>

// Upper bound for simultaneous BLE connections in this build. The real limit is
// set by the precompiled ESP32 BT libraries (CONFIG_BT_NIMBLE_MAX_CONNECTIONS=3,
// CONFIG_BT_CTRL_BLE_MAX_ACT=6). Raising it needs rebuilt libraries, not a sketch
// edit. The app may request less, never more.
constexpr uint8_t kBuildMaxConn = 3;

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
