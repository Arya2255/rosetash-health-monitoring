// Host test for the wifi_ap (update mode) command parser.
#include "wifi_update_command.h"

#include <cstdio>
#include <cstring>

static int failures = 0;

static void check(bool ok, const char* name) {
  std::printf("%s  %s\n", ok ? "PASS" : "FAIL", name);
  if (!ok) ++failures;
}

static bool parse(const char* s, roztash::WifiUpdateCommand& out, const char*& err) {
  return roztash::parseWifiUpdateCommand(s, std::strlen(s), out, err);
}

int main() {
  roztash::WifiUpdateCommand cmd;
  const char* err = nullptr;

  check(parse(R"({"action":"wifi_ap","state":"on","ssid":"Rosetash-gw-1","password":"Ab12Cd34","duration_s":600,"request_id":"req-1"})",
              cmd, err) && cmd.on && err == nullptr,
        "on with ssid+password+duration+request_id is accepted");
  check(std::strcmp(cmd.ssid, "Rosetash-gw-1") == 0 &&
            std::strcmp(cmd.password, "Ab12Cd34") == 0 &&
            cmd.duration_s == 600 && std::strcmp(cmd.request_id, "req-1") == 0,
        "parsed fields match");

  check(parse(R"({"action":"wifi_ap","state":"on","password":"abcdefgh"})", cmd, err) &&
            cmd.on && cmd.duration_s == roztash::kDefaultWifiApDurationS &&
            cmd.ssid[0] == '\0' && err == nullptr,
        "on without ssid/duration uses defaults");

  check(parse(R"({"action":"wifi_ap","state":"off"})", cmd, err) && !cmd.on && err == nullptr,
        "off is accepted");

  check(!parse(R"({"action":"wifi_ap","state":"on"})", cmd, err) && err != nullptr,
        "on without password is rejected");
  check(!parse(R"({"action":"wifi_ap","state":"on","password":"short"})", cmd, err),
        "password shorter than 8 is rejected");
  check(!parse(R"({"action":"wifi_ap","state":"on","password":"has space 1"})", cmd, err),
        "password with space is rejected");
  check(!parse(R"({"action":"wifi_ap","state":"on","password":"Ab12Cd34","duration_s":10})", cmd, err),
        "duration below 30 is rejected");
  check(!parse(R"({"action":"wifi_ap","state":"on","password":"Ab12Cd34","duration_s":7200})", cmd, err),
        "duration above 3600 is rejected");
  check(!parse(R"({"action":"wifi_ap","state":"on","password":"Ab12Cd34","duration_s":"600"})", cmd, err),
        "string duration is rejected");
  check(!parse(R"({"action":"wifi_ap","state":"ON","password":"Ab12Cd34"})", cmd, err),
        "uppercase state is rejected");
  check(!parse(R"({"action":"wifi_ap","state":"on","password":"Ab12Cd34","ssid":"0123456789012345678901234567890123"})", cmd, err),
        "ssid longer than 32 is rejected");
  check(!parse(R"({"action":"wifi_ap","state":"off","password":"Ab12Cd34"})", cmd, err),
        "off with extra fields is rejected");
  check(!parse(R"({"action":"wifi_ap","state":"on","password":"Ab12Cd34","foo":1})", cmd, err),
        "unknown field is rejected");
  check(!parse(R"({"action":"alarm","state":"on"})", cmd, err) && err != nullptr,
        "other actions are rejected");

  check(roztash::isWifiUpdateAction(R"({"action":"wifi_ap","state":"off"})",
                                    std::strlen(R"({"action":"wifi_ap","state":"off"})")),
        "isWifiUpdateAction recognizes wifi_ap");
  check(!roztash::isWifiUpdateAction(R"({"action":"alarm","state":"on"})",
                                     std::strlen(R"({"action":"alarm","state":"on"})")),
        "isWifiUpdateAction ignores other actions");

  std::printf("\n%s\n", failures ? "FAILED" : "wifi update command tests PASSED");
  return failures ? 1 : 0;
}
