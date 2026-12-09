// Host-side test for the gateway's battery decode (protocol.cpp only, no BLE).
//
// Real frames: the three band replies from the live run on 2026-12-09
// (feature 0x41, valid CRC16): 41 %, 28 % and 100 %. The request is the frame
// the gateway writes to 4cdabaa1 (counter 2), same bytes as tools/band_battery.py.
// Cases marked SYNTHETIC are built with the same codec and test the clamp only.
//
// Build & run (single line):
//   c++ -std=c++17 -O2 -Wall -Wextra -Werror battery_protocol_host_test.cpp ../gateway/protocol.cpp -I../gateway -o battery_host_test && ./battery_host_test
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <string>
#include <vector>

#include "protocol.h"

// Hex with optional spaces, e.g. "BA 21 00".
static std::vector<uint8_t> fromHex(const std::string& s) {
  std::string digits;
  for (char c : s)
    if (c != ' ') digits += c;
  std::vector<uint8_t> v;
  for (size_t i = 0; i + 1 < digits.size(); i += 2)
    v.push_back((uint8_t)strtol(digits.substr(i, 2).c_str(), nullptr, 16));
  return v;
}

static int failures = 0;

static void expect(bool cond, const std::string& what) {
  printf("%s  %s\n", cond ? "PASS" : "FAIL", what.c_str());
  if (!cond) failures++;
}

// Parse raw bytes, then run the battery decode the gateway uses.
static bool decode(const std::vector<uint8_t>& raw, uint8_t& percent) {
  fundo::Parsed p;
  if (!fundo::parseFrame(raw.data(), raw.size(), p)) return false;
  return fundo::batteryFromReply(p, percent);
}

int main() {
  // ---- request: the exact bytes the gateway writes to 4cdabaa1 -------------
  uint8_t buf[32];
  const size_t n = fundo::buildFrame(2, fundo::CMD_BATTERY, fundo::SUB_BATTERY_REQ,
                                     nullptr, 0, buf);
  const std::vector<uint8_t> want_req = fromHex("BA 21 00 05 85 A7 00 02 04 00 40 00 00");
  expect(n == want_req.size() && memcmp(buf, want_req.data(), n) == 0,
         "request 04,40 (counter 2) = BA 21 00 05 85 A7 00 02 04 00 40 00 00");
  const std::vector<uint8_t> request(buf, buf + n);

  // ---- live replies: percent read from data[0] -----------------------------
  struct Live {
    const char* hex;
    uint8_t percent;
    const char* name;
  };
  const Live live[] = {
      {"BA 31 00 07 59 2F 00 02 04 00 41 00 02 29 00", 41, "41 %"},
      {"BA 31 00 07 A3 4F 00 02 04 00 41 00 02 1C 00", 28, "28 %"},
      {"BA 31 00 07 22 BF 00 02 04 00 41 00 02 64 00", 100, "100 %"},
  };
  for (const auto& c : live) {
    uint8_t pct = 0xEE;
    const bool ok = decode(fromHex(c.hex), pct);
    char msg[160];
    snprintf(msg, sizeof msg, "live reply %s -> percent %u", c.name, (unsigned)pct);
    expect(ok && pct == c.percent, msg);
  }

  // ---- a bad CRC is rejected, so no value is published ---------------------
  std::vector<uint8_t> bad = fromHex("BA 31 00 07 59 2F 00 02 04 00 41 00 02 29 00");
  bad[4] ^= 0xFF;
  uint8_t pct = 0xEE;
  expect(!decode(bad, pct), "bad CRC reply is rejected (battery stays unknown)");

  // ---- the request echo (feature 0x40) is not a battery reply -------------
  expect(!decode(request, pct), "request echo (04,40) is not a battery reply");

  // ---- SYNTHETIC: values above 100 are clamped to 100 ----------------------
  const uint8_t p127[2] = {0x7F, 0x00};
  const size_t m1 = fundo::buildFrame(3, fundo::CMD_BATTERY, fundo::SUB_BATTERY,
                                      p127, 2, buf);
  const std::vector<uint8_t> f127(buf, buf + m1);
  expect(decode(f127, pct) && pct == 100, "SYNTHETIC 127 -> clamped to 100");

  const uint8_t p101[1] = {101};
  const size_t m2 = fundo::buildFrame(4, fundo::CMD_BATTERY, fundo::SUB_BATTERY,
                                      p101, 1, buf);
  const std::vector<uint8_t> f101(buf, buf + m2);
  expect(decode(f101, pct) && pct == 100, "SYNTHETIC 101 -> clamped to 100");

  // ---- SYNTHETIC: a reply without data is not a value ---------------------
  const size_t m3 = fundo::buildFrame(5, fundo::CMD_BATTERY, fundo::SUB_BATTERY,
                                      nullptr, 0, buf);
  const std::vector<uint8_t> empty(buf, buf + m3);
  expect(!decode(empty, pct), "SYNTHETIC reply without data is rejected");

  printf(failures ? "\n%d FAILURE(S)\n" : "\nALL TESTS PASSED\n", failures);
  return failures ? 1 : 0;
}
