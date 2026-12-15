// Host test for band assignment (no Arduino, no BLE).
// Build and run: see tests/test_firmware_host.py
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

#include "band_assignment.h"
#include "health_schedule.h"

using roztash::BandAssignment;
using roztash::PolicyMac;
using roztash::PolicyState;
using roztash::ScanPolicy;

static int g_checks = 0;
#define CHECK(cond)                                                    \
  do {                                                                 \
    ++g_checks;                                                        \
    if (!(cond)) {                                                     \
      std::fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
      std::exit(1);                                                    \
    }                                                                  \
  } while (0)

static PolicyMac mac(const char* text) {
  PolicyMac m{};
  std::memcpy(m.data(), text, 18);
  return m;
}

static bool parse(const std::string& json, BandAssignment& out, const char*& err) {
  return roztash::parseBandAssignment(json.data(), json.size(), out, err);
}

static void test_parse_valid() {
  BandAssignment a;
  const char* err = nullptr;
  CHECK(parse(R"({"v":1,"round":7,"valid_s":300,"macs":["aa:bb:cc:dd:ee:01","aa:bb:cc:dd:ee:02"]})",
              a, err));
  CHECK(err == nullptr);
  CHECK(a.set);
  CHECK(a.round == 7);
  CHECK(a.valid_s == 300);
  CHECK(a.count == 2);
  CHECK(a.contains("aa:bb:cc:dd:ee:02"));
  CHECK(!a.contains("aa:bb:cc:dd:ee:03"));
}

static void test_parse_empty_list_is_valid() {
  BandAssignment a;
  const char* err = nullptr;
  CHECK(parse(R"({"v":1,"round":1,"valid_s":60,"macs":[]})", a, err));
  CHECK(a.set && a.count == 0);
}

static void test_parse_rejects_bad_input_and_keeps_scratch_unset() {
  const char* cases[] = {
      R"({"v":2,"round":1,"valid_s":60,"macs":[]})",                       // version
      R"({"v":1,"round":1,"valid_s":0,"macs":[]})",                        // valid_s low
      R"({"v":1,"round":1,"valid_s":601,"macs":[]})",                      // valid_s high
      R"({"v":1,"round":1,"valid_s":60,"macs":["aa:bb:cc:dd:ee:01","aa:bb:cc:dd:ee:01"]})",  // dup
      R"({"v":1,"round":1,"valid_s":60,"macs":["AA:BB:CC:DD:EE:01"]})",   // upper case
      R"({"v":1,"round":1,"valid_s":60,"macs":["AA-BB-CC-DD-EE-01"]})",   // separator
      R"({"v":1,"round":1,"valid_s":60,"macs":"aa:bb:cc:dd:ee:01"})",     // not array
      R"({"v":1,"valid_s":60,"macs":[]})",                                 // no round
      R"({"v":1,"round":1,"valid_s":60,"macs":[]} trailing)",              // json
      "not json",
  };
  for (const char* c : cases) {
    BandAssignment a;
    const char* err = nullptr;
    CHECK(!parse(c, a, err));
    CHECK(err != nullptr);
    CHECK(!a.set);
  }
}

static void test_schedule_uses_only_assigned_bands() {
  ScanPolicy p;
  p.lease_s = 90;
  p.health_interval_s = 600;
  const char* macs[] = {"aa:bb:cc:dd:ee:01", "aa:bb:cc:dd:ee:02", "aa:bb:cc:dd:ee:03"};
  for (size_t i = 0; i < 3; ++i) {
    p.active[i] = mac(macs[i]);
    p.health[i] = mac(macs[i]);
  }
  p.active_count = p.health_count = 3;
  PolicyState state;
  state.apply(p, 0);

  roztash::HealthSchedule sched;
  CHECK(!sched.openIfDue(state, 0));           // first round waits one pause
  CHECK(sched.openIfDue(state, 5000));

  BandAssignment a;
  const char* err = nullptr;
  CHECK(parse(R"({"v":1,"round":3,"valid_s":300,"macs":["aa:bb:cc:dd:ee:02"]})", a, err));
  sched.setAssignment(a, 5000);
  CHECK(sched.assignmentActive(5000));
  CHECK(sched.assignedRound() == 3);

  PolicyMac out{};
  CHECK(sched.next(state, 5000, out));
  CHECK(std::memcmp(out.data(), macs[1], 17) == 0);  // only the assigned band
  CHECK(!sched.next(state, 5000, out));              // others skipped, round ends
  CHECK(!sched.active());
}

static void test_no_assignment_measures_full_list() {
  ScanPolicy p;
  p.lease_s = 90;
  p.health_interval_s = 600;
  p.active[0] = mac("aa:bb:cc:dd:ee:01");
  p.active[1] = mac("aa:bb:cc:dd:ee:02");
  p.health[0] = p.active[0];
  p.health[1] = p.active[1];
  p.active_count = p.health_count = 2;
  PolicyState state;
  state.apply(p, 0);

  roztash::HealthSchedule sched;
  CHECK(!sched.openIfDue(state, 0));  // arms the first round
  CHECK(sched.openIfDue(state, 5000));
  PolicyMac out{};
  int seen = 0;
  while (sched.next(state, 5000, out)) ++seen;
  CHECK(seen == 2);
}

static void test_expired_assignment_falls_back_to_full_list() {
  ScanPolicy p;
  p.lease_s = 900;
  p.health_interval_s = 600;
  p.active[0] = mac("aa:bb:cc:dd:ee:01");
  p.active[1] = mac("aa:bb:cc:dd:ee:02");
  p.health[0] = p.active[0];
  p.health[1] = p.active[1];
  p.active_count = p.health_count = 2;
  PolicyState state;
  state.apply(p, 0);

  BandAssignment a;
  const char* err = nullptr;
  CHECK(parse(R"({"v":1,"round":4,"valid_s":10,"macs":["aa:bb:cc:dd:ee:01"]})", a, err));
  roztash::HealthSchedule sched;
  sched.setAssignment(a, 0);
  CHECK(!sched.assignmentActive(10000));  // valid_s=10 ran out at 10 s

  CHECK(!sched.openIfDue(state, 10000));  // arms the first round
  CHECK(sched.openIfDue(state, 20000));
  PolicyMac out{};
  int seen = 0;
  while (sched.next(state, 20000, out)) ++seen;
  CHECK(seen == 2);
}

static void test_empty_assignment_measures_nothing() {
  ScanPolicy p;
  p.lease_s = 90;
  p.health_interval_s = 600;
  p.active[0] = mac("aa:bb:cc:dd:ee:01");
  p.health[0] = p.active[0];
  p.active_count = p.health_count = 1;
  PolicyState state;
  state.apply(p, 0);

  BandAssignment a;
  const char* err = nullptr;
  CHECK(parse(R"({"v":1,"round":5,"valid_s":300,"macs":[]})", a, err));
  roztash::HealthSchedule sched;
  sched.setAssignment(a, 0);
  CHECK(!sched.openIfDue(state, 0));
  CHECK(sched.openIfDue(state, 5000));
  PolicyMac out{};
  CHECK(!sched.next(state, 5000, out));
}

static void test_assignment_survives_millis_wrap() {
  BandAssignment a;
  const char* err = nullptr;
  CHECK(parse(R"({"v":1,"round":6,"valid_s":60,"macs":[]})", a, err));
  roztash::HealthSchedule sched;
  const uint32_t near_wrap = 0xFFFFF000u;
  sched.setAssignment(a, near_wrap);  // valid_until wraps past zero
  CHECK(sched.assignmentActive(near_wrap));
  CHECK(sched.assignmentActive(near_wrap + 30000));
  CHECK(!sched.assignmentActive(near_wrap + 61000));
}

int main() {
  test_parse_valid();
  test_parse_empty_list_is_valid();
  test_parse_rejects_bad_input_and_keeps_scratch_unset();
  test_schedule_uses_only_assigned_bands();
  test_no_assignment_measures_full_list();
  test_expired_assignment_falls_back_to_full_list();
  test_empty_assignment_measures_nothing();
  test_assignment_survives_millis_wrap();
  std::printf("OK - band assignment host tests passed (%d checks)\n", g_checks);
  return 0;
}
