// Host test for gas polling decisions (no Arduino). Run via tests/test_firmware_host.py
#include <cstdio>
#include <cstdlib>

#include "gas_monitor.h"

static int g_checks = 0;
#define CHECK(cond)                                                          \
  do {                                                                       \
    ++g_checks;                                                              \
    if (!(cond)) {                                                           \
      std::fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);   \
      std::exit(1);                                                          \
    }                                                                        \
  } while (0)

using roztash::GasMonitor;
using roztash::kGasPollMs;

static void test_first_reading_is_due_and_published() {
  GasMonitor g;
  CHECK(g.due(0));
  CHECK(g.observe(0, false));  // first reading always goes out
  CHECK(!g.detected());
}

static void test_poll_interval_is_200_ms() {
  GasMonitor g;
  g.observe(1000, false);
  CHECK(!g.due(1000 + kGasPollMs - 1));
  CHECK(g.due(1000 + kGasPollMs));
}

static void test_change_publishes_at_once_and_repeat_does_not() {
  GasMonitor g;
  g.observe(0, false);
  CHECK(g.observe(200, true));    // alarm: published in the same poll, no 60 s wait
  CHECK(g.detected());
  CHECK(!g.observe(400, true));   // still detected: no repeat publish from this path
  CHECK(g.observe(600, false));   // clear again: published
}

static void test_wraps_across_millis_overflow() {
  GasMonitor g;
  const uint32_t t = 0xFFFFFF00u;
  g.observe(t, false);
  CHECK(!g.due(t + 199));
  CHECK(g.due(t + 200));  // unsigned subtraction handles the wrap
}

int main() {
  test_first_reading_is_due_and_published();
  test_poll_interval_is_200_ms();
  test_change_publishes_at_once_and_repeat_does_not();
  test_wraps_across_millis_overflow();
  std::printf("OK - gas monitor host tests passed (%d checks)\n", g_checks);
  return 0;
}
