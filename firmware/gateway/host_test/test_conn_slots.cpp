// Host test for the connection slot planner (no Arduino, no BLE).
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "conn_slots.h"

using roztash::SlotPlanner;
using roztash::SlotState;

static int g_checks = 0;
#define CHECK(cond)                                                          \
  do {                                                                       \
    ++g_checks;                                                              \
    if (!(cond)) {                                                           \
      std::fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);   \
      std::exit(1);                                                          \
    }                                                                        \
  } while (0)

static const char* A = "aa:bb:cc:dd:ee:01";
static const char* B = "aa:bb:cc:dd:ee:02";
static const char* C = "aa:bb:cc:dd:ee:03";
static const char* D = "aa:bb:cc:dd:ee:04";

// Walks a Connected slot through Measuring and Done, then releases it.
static void finishScheduled(SlotPlanner& p, int slot) {
  CHECK(p.advance(slot, SlotState::Measuring, "measuring"));
  CHECK(p.advance(slot, SlotState::Done, "measured"));
  CHECK(p.release(slot, "released"));
}

static void test_reserves_one_manual_slot_for_max_conn_two_or_more() {
  SlotPlanner p3(3);
  CHECK(p3.manualSlot() == 2);
  CHECK(p3.scheduledCapacity() == 2);
  SlotPlanner p1(1);
  CHECK(p1.manualSlot() == -1);       // one slot only: no reservation
  CHECK(p1.scheduledCapacity() == 1);
  SlotPlanner p10(10);
  CHECK(p10.scheduledCapacity() == 9 && p10.manualSlot() == 9);
  SlotPlanner p99(99);                 // clamped to the array size
  CHECK(p99.capacity() == SlotPlanner::kMaxSlots);
}

static void test_scheduled_fills_only_the_scheduled_pool() {
  SlotPlanner p(3);
  auto a = p.admitScheduled(A);
  CHECK(a.ok && a.slot == 0);
  // connections start one after another: a second connect waits while the first is Connecting
  auto b = p.admitScheduled(B);
  CHECK(!b.ok && std::strcmp(b.reason, "connecting_elsewhere") == 0);
  CHECK(p.advance(0, SlotState::Connected, "connected"));
  b = p.admitScheduled(B);
  CHECK(b.ok && b.slot == 1);
  CHECK(p.advance(1, SlotState::Connected, "connected"));
  // both scheduled slots are held open; the reserved slot is not used by scheduled
  auto c = p.admitScheduled(C);
  CHECK(!c.ok && std::strcmp(c.reason, "controller_full") == 0);
  CHECK(p.busyCount() == 2);
}

static void test_manual_uses_reserved_slot_and_is_refused_when_busy() {
  SlotPlanner p(3);
  auto m = p.admitManual(D);
  CHECK(m.ok && m.slot == 2);
  auto m2 = p.admitManual(C);
  CHECK(!m2.ok && std::strcmp(m2.reason, "manual_busy") == 0);
}

static void test_band_busy_scheduled_refuses_manual_for_same_band() {
  SlotPlanner p(3);
  CHECK(p.admitScheduled(A).ok);
  CHECK(p.advance(0, SlotState::Connected, "connected"));
  auto m = p.admitManual(A);
  CHECK(!m.ok && std::strcmp(m.reason, "band_busy_scheduled") == 0);
  // a different band is fine for manual while scheduled runs
  CHECK(p.admitManual(B).ok);
}

static void test_manual_band_blocks_scheduled_for_same_band() {
  SlotPlanner p(3);
  CHECK(p.admitManual(A).ok);
  auto s = p.admitScheduled(A);
  CHECK(!s.ok && std::strcmp(s.reason, "band_busy_manual") == 0);
}

static void test_already_active_for_same_scheduled_band() {
  SlotPlanner p(3);
  CHECK(p.admitScheduled(A).ok);
  CHECK(p.advance(0, SlotState::Connected, "connected"));
  auto again = p.admitScheduled(A);
  CHECK(!again.ok && std::strcmp(again.reason, "already_active") == 0);
}

static void test_scheduled_slot_is_reusable_after_release() {
  SlotPlanner p(2);  // one scheduled slot, one manual
  CHECK(p.scheduledCapacity() == 1);
  CHECK(p.admitScheduled(A).ok);
  CHECK(p.advance(0, SlotState::Connected, "connected"));
  finishScheduled(p, 0);
  CHECK(p.admitScheduled(B).ok);
  CHECK(!p.bandBusy(A));
}

static void test_illegal_moves_are_refused_and_logged() {
  SlotPlanner p(3);
  CHECK(p.admitScheduled(A).ok);
  CHECK(!p.advance(0, SlotState::Measuring, "skip"));   // Connecting -> Measuring is not allowed
  CHECK(!p.release(0, "too-early"));                    // only Done or Failed can be released
  CHECK(p.slot(0).state == SlotState::Connecting);
  SlotPlanner::Event ev[SlotPlanner::kEventRing];
  const int n = p.drain(ev, SlotPlanner::kEventRing);
  CHECK(n == 3);  // connecting, illegal, illegal
  CHECK(std::strcmp(ev[1].reason, "illegal") == 0);
  CHECK(std::strcmp(ev[2].reason, "illegal") == 0);
}

static void test_failure_path_logs_reason_and_frees_slot() {
  SlotPlanner p(3);
  CHECK(p.admitScheduled(A).ok);
  CHECK(p.advance(0, SlotState::Failed, "connect_timeout"));
  CHECK(p.release(0, "released_after_failure"));
  SlotPlanner::Event ev[SlotPlanner::kEventRing];
  const int n = p.drain(ev, SlotPlanner::kEventRing);
  CHECK(n == 3);
  CHECK(ev[0].to == SlotState::Connecting && std::strcmp(ev[0].reason, "scheduled") == 0);
  CHECK(ev[1].to == SlotState::Failed && std::strcmp(ev[1].reason, "connect_timeout") == 0);
  CHECK(ev[2].to == SlotState::Free && std::strcmp(ev[2].mac, A) == 0);
  CHECK(!p.bandBusy(A));
}

static void test_event_ring_keeps_newest_when_full() {
  SlotPlanner p(3);
  for (int i = 0; i < 12; ++i) {  // 4 events per cycle: 48 events into a ring of 16
    CHECK(p.admitManual(A).ok);
    CHECK(p.advance(2, SlotState::Connected, "connected"));
    CHECK(p.advance(2, SlotState::Failed, "fail"));
    CHECK(p.release(2, "release"));
  }
  SlotPlanner::Event ev[SlotPlanner::kEventRing];
  const int n = p.drain(ev, SlotPlanner::kEventRing);
  CHECK(n == SlotPlanner::kEventRing);
  CHECK(ev[n - 1].to == SlotState::Free && std::strcmp(ev[n - 1].reason, "release") == 0);
  CHECK(ev[0].slot == 2);
}

int main() {
  test_reserves_one_manual_slot_for_max_conn_two_or_more();
  test_scheduled_fills_only_the_scheduled_pool();
  test_manual_uses_reserved_slot_and_is_refused_when_busy();
  test_band_busy_scheduled_refuses_manual_for_same_band();
  test_manual_band_blocks_scheduled_for_same_band();
  test_already_active_for_same_scheduled_band();
  test_scheduled_slot_is_reusable_after_release();
  test_illegal_moves_are_refused_and_logged();
  test_failure_path_logs_reason_and_frees_slot();
  test_event_ring_keeps_newest_when_full();
  std::printf("OK - connection slot host tests passed (%d checks)\n", g_checks);
  return 0;
}
