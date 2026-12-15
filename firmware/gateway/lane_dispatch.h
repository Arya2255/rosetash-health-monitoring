// Dispatch rules for the scheduled health lanes (lane 0 = primary BLE lane,
// lane 1 = second scheduled lane). Pure logic, no BLE or Arduino types:
// host tested in host_test/test_lane_dispatch.cpp.
//
// Rules:
//  - A round opens only when every scheduled lane is idle.
//  - A band goes to the first idle lane; a band already measured by any lane is
//    never started twice.
#pragma once

#include <cstdint>
#include <cstring>

namespace roztash {

// First idle lane, or -1 when every lane is busy.
inline int firstFreeLane(const bool* busy, int lanes) {
  for (int i = 0; i < lanes; ++i)
    if (!busy[i]) return i;
  return -1;
}

// A round may open only when no lane still has a job.
inline bool roundMayOpen(const bool* busy, int lanes) {
  for (int i = 0; i < lanes; ++i)
    if (busy[i]) return false;
  return true;
}

// True when a lane is already measuring `mac`. An empty job_macs[i] means idle.
inline bool bandInFlight(const char* const* job_macs, int lanes, const char* mac) {
  for (int i = 0; i < lanes; ++i)
    if (job_macs[i] && job_macs[i][0] && strcmp(job_macs[i], mac) == 0) return true;
  return false;
}

}  // namespace roztash
