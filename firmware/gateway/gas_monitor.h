// Gas line polling, independent of BLE and the health window. Decides when the
// line must be read and when a change must be published at once.
// No Arduino dependencies: host tested.
#pragma once

#include <cstdint>

namespace roztash {

constexpr uint32_t kGasPollMs = 200;

class GasMonitor {
 public:
  // True when the line should be read now (first read, or the interval has passed).
  bool due(uint32_t now) const {
    return !known_ || static_cast<uint32_t>(now - last_poll_ms_) >= kGasPollMs;
  }
  // Record a reading taken at `now`. Returns true when it must be published now:
  // the first reading, or a change of state. Unchanged readings are not published.
  bool observe(uint32_t now, bool detected) {
    const bool changed = !known_ || detected != detected_;
    known_ = true;
    detected_ = detected;
    last_poll_ms_ = now;
    return changed;
  }
  bool detected() const { return detected_; }

 private:
  bool known_ = false;
  bool detected_ = false;
  uint32_t last_poll_ms_ = 0;
};

}  // namespace roztash
