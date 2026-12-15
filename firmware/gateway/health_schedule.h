#pragma once
#include <algorithm>
#include "band_assignment.h"
#include "scan_policy.h"
namespace roztash {
// Main-loop only. Continuous monitoring rounds: there is no fixed period.
// A round snapshots the assigned MACs, sorted by priority, and runs them one
// by one. The next round opens kRoundPauseMs after the previous one closed.
// A window snapshots assigned MACs, never sighting slot indices.
// Priority inside a round: bands that failed their last round, then bands that
// were never measured, then the band with the oldest successful measurement.
constexpr uint32_t kRoundPauseMs = 5000;

class HealthSchedule {
 public:
  void sync(const PolicyState& state, uint32_t now) {
    if (!state.ready(now) || state.policy().health_count == 0) {
      enabled_ = active_ = false;
      count_ = cursor_ = 0;
      return;
    }
    if (!enabled_) {
      enabled_ = true;
      round_end_ms_ = now;  // the first round waits one pause after the policy is ready
    }
    // A removal stays removed for this snapshot even if later re-added.
    for (size_t i = cursor_; i < count_; ++i)
      if (!state.allowsHealth(snapshot_[i].data(), now)) snapshot_[i][0] = 0;
  }
  bool openIfDue(const PolicyState& state, uint32_t now) {
    sync(state, now);
    if (!enabled_ || active_ || uint32_t(now - round_end_ms_) < kRoundPauseMs) return false;
    ++generation_;
    count_ = state.policy().health_count;
    for (size_t i = 0; i < count_; ++i) ranked_[i] = rank(state.policy().health[i], i);
    std::sort(ranked_.begin(), ranked_.begin() + count_, [](const Ranked& a, const Ranked& b) {
      return a.key != b.key ? a.key < b.key : a.index < b.index;
    });
    for (size_t i = 0; i < count_; ++i) snapshot_[i] = state.policy().health[ranked_[i].index];
    cursor_ = 0;
    active_ = true;
    return true;
  }
  // Round assignment: while it is valid, bands not listed in it are skipped
  // for this gateway (not counted as failures). Without one, the full list applies.
  void setAssignment(const BandAssignment& a, uint32_t now) {
    assignment_ = a;
    assignment_.valid_until_ms = now + a.valid_s * 1000UL;
  }
  uint32_t assignedRound() const { return assignment_.round; }
  bool assignmentActive(uint32_t now) const { return assignment_.active(now); }
  bool next(const PolicyState& state, uint32_t now, PolicyMac& out) {
    sync(state, now);
    if (!active_) return false;
    while (cursor_ < count_) {
      const PolicyMac& mac = snapshot_[cursor_++];
      if (assignment_.active(now) && !assignment_.contains(mac.data())) continue;
      if (state.allowsHealth(mac.data(), now)) { out = mac; return true; }
    }
    active_ = false;
    round_end_ms_ = now;
    return false;
  }
  // Outcome of a band's measurement, used only for the next round's priority.
  void markOk(const PolicyMac& mac, uint32_t now) {
    if (Track* t = track(mac)) { t->failed = false; t->ok_ms = now; t->ok = true; }
  }
  void markFailed(const PolicyMac& mac) {
    if (Track* t = track(mac)) t->failed = true;
  }
  bool active() const { return active_; }
  uint32_t generation() const { return generation_; }

 private:
  struct Track {
    PolicyMac mac{};
    bool used = false, failed = false, ok = false;
    uint32_t ok_ms = 0;
  };
  struct Ranked {
    uint64_t key = 0;
    size_t index = 0;
  };

  Track* track(const PolicyMac& mac) {
    Track* free_slot = nullptr;
    for (auto& t : tracks_) {
      if (t.used && std::memcmp(t.mac.data(), mac.data(), mac.size()) == 0) return &t;
      if (!t.used && !free_slot) free_slot = &t;
    }
    if (!free_slot) return nullptr;  // table full: that band keeps the neutral priority
    free_slot->used = true;
    free_slot->mac = mac;
    return free_slot;
  }
  Ranked rank(const PolicyMac& mac, size_t index) {
    const Track* t = nullptr;
    for (const auto& c : tracks_)
      if (c.used && std::memcmp(c.mac.data(), mac.data(), mac.size()) == 0) { t = &c; break; }
    uint64_t tier = 1;  // never measured or unknown
    uint32_t ok_ms = 0;
    if (t && t->failed) tier = 0;
    else if (t && t->ok) { tier = 2; ok_ms = t->ok_ms; }
    return Ranked{(tier << 32) | ok_ms, index};
  }

  BandAssignment assignment_{};
  std::array<PolicyMac, kMaxPolicyMacs> snapshot_{};
  std::array<Track, kMaxPolicyMacs> tracks_{};
  std::array<Ranked, kMaxPolicyMacs> ranked_{};
  size_t cursor_ = 0, count_ = 0;
  uint32_t round_end_ms_ = 0;
  uint32_t generation_ = 0;
  bool enabled_ = false, active_ = false;
};
}  // namespace roztash
