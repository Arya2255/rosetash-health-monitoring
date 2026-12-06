#pragma once

#include <Arduino.h>
#include <cstddef>
#include <cstdint>

namespace roztash {

class GatewayLog {
 public:
  static constexpr size_t kCapacity = 32;
  static constexpr size_t kLineBytes = 128;

  static void record(const char* level, const char* format, ...);
  static size_t copySnapshot(uint32_t* uptime_ms, char lines[][kLineBytes],
                             size_t capacity);
};

}  // namespace roztash
