#include "gateway_log.h"

#include <cstdarg>
#include <cstdio>
#include <cstring>

namespace roztash {
namespace {

struct Entry {
  uint32_t uptime_ms = 0;
  char line[GatewayLog::kLineBytes] = {0};
};

Entry entries[GatewayLog::kCapacity];
size_t next_entry = 0;
size_t entry_count = 0;
portMUX_TYPE log_mux = portMUX_INITIALIZER_UNLOCKED;

bool isHex(char c) {
  return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') ||
         (c >= 'A' && c <= 'F');
}

void redactMacs(char* line) {
  const size_t length = std::strlen(line);
  for (size_t i = 0; i + 17 <= length; ++i) {
    bool match = true;
    for (size_t j = 0; j < 17; ++j) {
      if (j % 3 == 2 ? line[i + j] != ':' : !isHex(line[i + j])) {
        match = false;
        break;
      }
    }
    if (!match) continue;
    line[i + 6] = line[i + 7] = '*';
    line[i + 9] = line[i + 10] = '*';
    i += 16;
  }
}

}  // namespace

void GatewayLog::record(const char* level, const char* format, ...) {
  char line[kLineBytes] = {0};
  va_list args;
  va_start(args, format);
  std::vsnprintf(line, sizeof line, format, args);
  va_end(args);
  redactMacs(line);

  const uint32_t now = millis();
  portENTER_CRITICAL(&log_mux);
  Entry& entry = entries[next_entry];
  entry.uptime_ms = now;
  std::snprintf(entry.line, sizeof entry.line, "%s %s",
                level ? level : "INFO", line);
  next_entry = (next_entry + 1) % kCapacity;
  if (entry_count < kCapacity) ++entry_count;
  portEXIT_CRITICAL(&log_mux);

  Serial.printf("[diag] +%lu ms %s %s\n", (unsigned long)now,
                level ? level : "INFO", line);
}

size_t GatewayLog::copySnapshot(uint32_t* uptime_ms, char lines[][kLineBytes],
                                size_t capacity) {
  if (!uptime_ms || !lines || !capacity) return 0;
  portENTER_CRITICAL(&log_mux);
  const size_t count = entry_count < capacity ? entry_count : capacity;
  const size_t oldest = (next_entry + kCapacity - entry_count) % kCapacity;
  const size_t skip = entry_count - count;
  for (size_t i = 0; i < count; ++i) {
    const Entry& entry = entries[(oldest + skip + i) % kCapacity];
    uptime_ms[i] = entry.uptime_ms;
    std::strncpy(lines[i], entry.line, kLineBytes - 1);
    lines[i][kLineBytes - 1] = '\0';
  }
  portEXIT_CRITICAL(&log_mux);
  return count;
}

}  // namespace roztash
