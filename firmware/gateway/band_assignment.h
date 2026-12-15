// Per-round band assignment from the app (roztash/<gw>/assign).
// This gateway measures only the bands listed here, until valid_s runs out.
// Scanning and RSSI reporting are not affected: every gateway still hears every
// band, so the app can weight positions. No Arduino dependencies: host tested.
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>

#include "scan_policy.h"
#include "scan_policy_json.h"

namespace roztash {

constexpr uint32_t kMaxAssignValidS = 600;

struct BandAssignment {
  bool set = false;
  uint32_t round = 0;
  uint32_t valid_s = 0;         // as received
  uint32_t valid_until_ms = 0;  // set on receipt: received + valid_s
  size_t count = 0;
  std::array<PolicyMac, kMaxPolicyMacs> macs{};

  // Millisecond clock wraps; compare the signed difference.
  bool active(uint32_t now) const {
    return set && static_cast<int32_t>(valid_until_ms - now) > 0;
  }
  bool contains(const char* mac) const { return containsMac(macs.data(), count, mac); }
};

// Exactly one top-level object, nothing after it. ArduinoJson ignores trailing bytes,
// so check the braces ourselves (same rule as the scan policy).
inline bool singleTopLevelObject(const char* data, size_t size) {
  auto ws = [](char c) { return c == ' ' || c == '\n' || c == '\r' || c == '\t'; };
  size_t first = 0;
  while (first < size && ws(data[first])) ++first;
  if (first == size || data[first] != '{') return false;
  unsigned depth = 0;
  bool quoted = false, escaped = false;
  for (size_t i = first; i < size; ++i) {
    const char c = data[i];
    if (quoted) {
      if (escaped) escaped = false;
      else if (c == '\\') escaped = true;
      else if (c == '"') quoted = false;
    } else if (c == '"') quoted = true;
    else if (c == '{' || c == '[') ++depth;
    else if (c == '}' || c == ']') {
      if (!depth) return false;
      if (--depth == 0) {
        for (size_t j = i + 1; j < size; ++j)
          if (!ws(data[j])) return false;
        return true;
      }
    }
  }
  return false;
}

// Strict parse, same policy as the scan policy: on failure `out` is not installed.
//   {"v":1,"round":7,"valid_s":300,"macs":["AA:BB:CC:DD:EE:FF", ...]}
// An empty list is valid and means "measure nothing this round".
inline bool parseBandAssignment(const char* data, size_t size, BandAssignment& out,
                                const char*& error) {
  error = "json";
  if (!singleTopLevelObject(data, size)) return false;
  JsonDocument doc;
  if (deserializeJson(doc, data, size, DeserializationOption::NestingLimit(3))) return false;
  if (!doc.is<JsonObject>()) return false;
  error = "version";
  if (!doc["v"].is<uint32_t>() || doc["v"].as<uint32_t>() != 1) return false;
  error = "round";
  if (!doc["round"].is<uint32_t>()) return false;
  error = "valid_s";
  if (!doc["valid_s"].is<uint32_t>()) return false;
  const uint32_t valid_s = doc["valid_s"].as<uint32_t>();
  if (valid_s < 1 || valid_s > kMaxAssignValidS) return false;
  error = "macs";
  if (!doc["macs"].is<JsonArray>()) return false;
  JsonArrayConst macs = doc["macs"].as<JsonArrayConst>();
  error = "capacity";
  if (macs.size() > kMaxPolicyMacs) return false;

  out.count = 0;
  for (JsonVariantConst item : macs) {
    error = "mac_format";
    if (!item.is<const char*>()) return false;
    const JsonString text = item.as<JsonString>();
    const char* mac = text.c_str();
    if (text.size() != 17 || !canonicalMac(mac)) return false;
    error = "duplicate_mac";
    if (containsMac(out.macs.data(), out.count, mac)) return false;
    std::memcpy(out.macs[out.count++].data(), mac, 18);
  }
  out.round = doc["round"].as<uint32_t>();
  out.valid_s = valid_s;
  out.set = true;
  error = nullptr;
  return true;
}

}  // namespace roztash
