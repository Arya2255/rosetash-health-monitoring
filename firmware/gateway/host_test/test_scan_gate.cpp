// Host test: scan/connect coordination rules (scan_gate.h).
// Build: g++ -std=c++17 -Wall -Wextra -Werror -I.. test_scan_gate.cpp
#include <cstdio>
#include "../scan_gate.h"

static int checks = 0;
#define CHECK(cond) do { ++checks; if (!(cond)) { std::printf("FAIL line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

int main() {
  using roztash::canStartScan;

  // Stock host: the stack stops the scan for a connection, so no restart while
  // a connect is in flight.
  CHECK(canStartScan(false, false, false));
  CHECK(!canStartScan(false, true, false));

  // Built with scan-while-connect: the scan may restart even mid-connect.
  CHECK(canStartScan(true, false, false));
  CHECK(canStartScan(true, true, false));

  // The shared gate always wins: no new scan while a connect holds it.
  CHECK(!canStartScan(false, false, true));
  CHECK(!canStartScan(true, true, true));

  std::printf("OK - %d scan gate checks passed\n", checks);
  return 0;
}
