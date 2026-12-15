// Connection slot planner for the gateway's BLE central. Pure logic, no BLE or
// Arduino types: host tested (host_test/test_conn_slots.cpp).
//
// Rules:
//  - Up to `max_conn` bands are connected at the same time.
//  - One slot is reserved for the manual measurement when max_conn >= 2; the
//    scheduled pool is the rest. A manual request never takes a scheduled slot.
//  - Only one slot may be in Connecting at a time: connections start one after
//    another, then stay open together.
//  - A band already in a scheduled slot is refused for manual (band_busy_scheduled);
//    a band held by manual is refused for scheduled (band_busy_manual).
//  - Every state change is recorded in a small ring so the caller can log it
//    with the reason. Illegal moves are refused and recorded as "illegal".
#pragma once

#include <cstdint>
#include <cstring>

namespace roztash {

enum class SlotState : uint8_t { Free, Connecting, Connected, Measuring, Done, Failed };
enum class SlotOwner : uint8_t { None, Scheduled, Manual };

inline const char* slotStateName(SlotState s) {
  switch (s) {
    case SlotState::Free: return "free";
    case SlotState::Connecting: return "connecting";
    case SlotState::Connected: return "connected";
    case SlotState::Measuring: return "measuring";
    case SlotState::Done: return "done";
    case SlotState::Failed: return "failed";
  }
  return "unknown";
}

class SlotPlanner {
 public:
  static constexpr int kMaxSlots = 10;
  static constexpr int kEventRing = 16;

  struct Slot {
    SlotState state = SlotState::Free;
    SlotOwner owner = SlotOwner::None;
    char mac[18] = {0};
  };
  struct Admit {
    bool ok = false;
    int slot = -1;
    const char* reason = "";
  };
  struct Event {
    int slot = -1;
    SlotState from = SlotState::Free;
    SlotState to = SlotState::Free;
    char mac[18] = {0};
    const char* reason = "";
  };

  explicit SlotPlanner(int max_conn) {
    if (max_conn < 1) max_conn = 1;
    if (max_conn > kMaxSlots) max_conn = kMaxSlots;
    total_ = max_conn;
    manual_ = max_conn >= 2 ? max_conn - 1 : -1;
  }

  int capacity() const { return total_; }
  int manualSlot() const { return manual_; }
  int scheduledCapacity() const { return manual_ >= 0 ? manual_ : total_; }

  Admit admitScheduled(const char* mac) {
    if (bandIn(mac, SlotOwner::Manual) >= 0) return refuse("band_busy_manual");
    if (bandIn(mac, SlotOwner::Scheduled) >= 0) return refuse("already_active");
    if (anyConnecting()) return refuse("connecting_elsewhere");
    for (int i = 0; i < scheduledCapacity(); ++i) {
      if (slots_[i].state == SlotState::Free) return start(i, SlotOwner::Scheduled, mac, "scheduled");
    }
    return refuse("controller_full");
  }

  Admit admitManual(const char* mac) {
    if (manual_ < 0) return refuse("no_manual_slot");
    if (bandIn(mac, SlotOwner::Scheduled) >= 0) return refuse("band_busy_scheduled");
    if (slots_[manual_].state != SlotState::Free) return refuse("manual_busy");
    if (anyConnecting()) return refuse("connecting_elsewhere");
    return start(manual_, SlotOwner::Manual, mac, "manual");
  }

  // Moves a slot to `to` if that move is allowed; otherwise records "illegal".
  bool advance(int slot, SlotState to, const char* reason) {
    if (slot < 0 || slot >= total_) return false;
    Slot& s = slots_[slot];
    if (!legal(s.state, to)) {
      record(slot, s.state, s.state, s.mac, "illegal");
      return false;
    }
    record(slot, s.state, to, s.mac, reason);
    s.state = to;
    return true;
  }

  // Frees a slot that is Done or Failed.
  bool release(int slot, const char* reason) {
    if (slot < 0 || slot >= total_) return false;
    Slot& s = slots_[slot];
    if (s.state != SlotState::Done && s.state != SlotState::Failed) {
      record(slot, s.state, s.state, s.mac, "illegal");
      return false;
    }
    record(slot, s.state, SlotState::Free, s.mac, reason);
    s = Slot{};
    return true;
  }

  bool bandBusy(const char* mac) const { return bandIn(mac, SlotOwner::None) >= 0; }
  const Slot& slot(int i) const { return slots_[i]; }
  int busyCount() const {
    int n = 0;
    for (int i = 0; i < total_; ++i) n += slots_[i].state != SlotState::Free;
    return n;
  }
  // Events since the last drain, oldest first. Returns how many were copied.
  int drain(Event* out, int cap) {
    int n = 0;
    while (n < cap && ring_count_ > 0) {
      out[n++] = ring_[ring_tail_];
      ring_tail_ = (ring_tail_ + 1) % kEventRing;
      --ring_count_;
    }
    return n;
  }

 private:
  static bool legal(SlotState from, SlotState to) {
    switch (from) {
      case SlotState::Connecting: return to == SlotState::Connected || to == SlotState::Failed;
      case SlotState::Connected: return to == SlotState::Measuring || to == SlotState::Failed;
      case SlotState::Measuring: return to == SlotState::Done || to == SlotState::Failed;
      default: return false;
    }
  }

  bool anyConnecting() const {
    for (int i = 0; i < total_; ++i) if (slots_[i].state == SlotState::Connecting) return true;
    return false;
  }

  // Index of a non-free slot holding `mac` with `owner` (None matches any owner), or -1.
  int bandIn(const char* mac, SlotOwner owner) const {
    for (int i = 0; i < total_; ++i) {
      const Slot& s = slots_[i];
      if (s.state == SlotState::Free || std::strcmp(s.mac, mac) != 0) continue;
      if (owner == SlotOwner::None || s.owner == owner) return i;
    }
    return -1;
  }

  Admit start(int i, SlotOwner owner, const char* mac, const char* reason) {
    Slot& s = slots_[i];
    std::strncpy(s.mac, mac, sizeof s.mac - 1);
    s.mac[sizeof s.mac - 1] = '\0';
    s.owner = owner;
    record(i, SlotState::Free, SlotState::Connecting, s.mac, reason);
    s.state = SlotState::Connecting;
    Admit a;
    a.ok = true;
    a.slot = i;
    a.reason = "";
    return a;
  }

  static Admit refuse(const char* reason) {
    Admit a;
    a.reason = reason;
    return a;
  }

  void record(int slot, SlotState from, SlotState to, const char* mac, const char* reason) {
    Event& e = ring_[ring_head_];
    e.slot = slot;
    e.from = from;
    e.to = to;
    std::strncpy(e.mac, mac, sizeof e.mac - 1);
    e.mac[sizeof e.mac - 1] = '\0';
    e.reason = reason;
    ring_head_ = (ring_head_ + 1) % kEventRing;
    if (ring_count_ < kEventRing) ++ring_count_;
    else ring_tail_ = (ring_tail_ + 1) % kEventRing;  // overwrite oldest
  }

  int total_ = 1;
  int manual_ = -1;
  Slot slots_[kMaxSlots]{};
  Event ring_[kEventRing]{};
  int ring_head_ = 0;
  int ring_tail_ = 0;
  int ring_count_ = 0;
};

}  // namespace roztash
