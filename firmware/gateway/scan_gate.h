// Scan/connect coordination for the passive scan lane. Pure logic, no BLE or
// Arduino types: host tested in host_test/test_scan_gate.cpp.
//
// The linked BLE host may be built with
// CONFIG_BT_NIMBLE_HOST_ALLOW_CONNECT_WITH_SCAN. Then initiating a connection
// no longer cancels the passive scan, so RSSI and presence keep flowing while
// a band is being connected. A stock library returns BLE_HS_EBUSY instead and
// stops the scan for the connection, so there the scan may only restart after
// the shared connect gate is free again.
#pragma once

namespace roztash {

// May the passive scan (re)start now?
//  - never while a connect is in flight on a stock host;
//  - any time the gate is free when the build allows connect-with-scan.
inline bool canStartScan(bool buildAllowsConnectWithScan, bool connecting, bool gateBusy) {
  if (gateBusy) return false;
  return buildAllowsConnectWithScan || !connecting;
}

}  // namespace roztash
