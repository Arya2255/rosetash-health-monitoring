// Host test: scheduled lane dispatch rules (lane_dispatch.h).
// Build: g++ -std=c++17 -Wall -Wextra -Werror -I.. test_lane_dispatch.cpp
#include <cstdio>
#include "../lane_dispatch.h"

static int checks = 0;
#define CHECK(cond) do { ++checks; if (!(cond)) { std::printf("FAIL line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

int main() {
  using roztash::bandInFlight;
  using roztash::firstFreeLane;
  using roztash::roundMayOpen;

  const bool idle2[2] = {false, false};
  const bool one_busy[2] = {true, false};
  const bool other_busy[2] = {false, true};
  const bool both_busy[2] = {true, true};
  CHECK(firstFreeLane(idle2, 2) == 0);
  CHECK(firstFreeLane(one_busy, 2) == 1);
  CHECK(firstFreeLane(other_busy, 2) == 0);
  CHECK(firstFreeLane(both_busy, 2) == -1);
  CHECK(firstFreeLane(both_busy, 0) == -1);

  CHECK(roundMayOpen(idle2, 2));
  CHECK(!roundMayOpen(one_busy, 2));
  CHECK(!roundMayOpen(other_busy, 2));
  CHECK(!roundMayOpen(both_busy, 2));
  CHECK(roundMayOpen(idle2, 1));

  const char* none[2] = {"", ""};
  const char* lane0[2] = {"aa:bb:cc:dd:ee:01", ""};
  const char* lane1[2] = {"", "aa:bb:cc:dd:ee:02"};
  CHECK(!bandInFlight(none, 2, "aa:bb:cc:dd:ee:01"));
  CHECK(bandInFlight(lane0, 2, "aa:bb:cc:dd:ee:01"));
  CHECK(!bandInFlight(lane0, 2, "aa:bb:cc:dd:ee:02"));
  CHECK(bandInFlight(lane1, 2, "aa:bb:cc:dd:ee:02"));
  CHECK(!bandInFlight(lane1, 2, "aa:bb:cc:dd:ee:01"));
  const char* nulls[2] = {nullptr, nullptr};
  CHECK(!bandInFlight(nulls, 2, "aa:bb:cc:dd:ee:01"));

  std::printf("OK - %d lane dispatch checks passed\n", checks);
  return 0;
}
