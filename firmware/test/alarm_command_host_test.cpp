// Host test for the alarm (relay) command parser.
#include "alarm_command.h"

#include <cstdio>
#include <cstring>

static int failures = 0;

static void check(bool ok, const char* name) {
  std::printf("%s  %s\n", ok ? "PASS" : "FAIL", name);
  if (!ok) ++failures;
}

static bool parse(const char* s, bool& on, const char*& err) {
  return roztash::parseAlarmCommand(s, std::strlen(s), on, err);
}

int main() {
  bool on = false;
  const char* err = nullptr;

  check(parse(R"({"action":"alarm","state":"on"})", on, err) && on && err == nullptr,
        "state on is accepted");
  check(parse(R"({"action":"alarm","state":"off"})", on, err) && !on && err == nullptr,
        "state off is accepted");
  check(!parse(R"({"action":"alarm","state":"ON"})", on, err),
        "uppercase state is rejected");
  check(!parse(R"({"action":"alarm","state":"blink"})", on, err),
        "unknown state is rejected");
  check(!parse(R"({"action":"alarm","state":1})", on, err),
        "numeric state is rejected");
  check(!parse(R"({"action":"alarm"})", on, err),
        "missing state is rejected");
  check(!parse(R"({"action":"alarm","state":"on","ttl_s":5})", on, err) &&
            err && std::strcmp(err, "unexpected_fields") == 0,
        "extra field is rejected");
  check(!parse(R"({"action":"measure_temp","state":"on"})", on, err),
        "other action is rejected by the alarm parser");
  check(!parse(R"({"action":"alarm","state":"on"} trailing)", on, err),
        "trailing bytes are rejected");
  check(!parse("not json", on, err), "invalid JSON is rejected");

  const char* alarm = R"({"action":"alarm","state":"on"})";
  const char* temp = R"({"action":"measure_temp","request_id":"temp-00000000000000000000000000000000","ttl_s":10})";
  check(roztash::isAlarmAction(alarm, std::strlen(alarm)), "isAlarmAction true for alarm");
  check(!roztash::isAlarmAction(temp, std::strlen(temp)),
        "isAlarmAction false for measure_temp");

  std::printf(failures ? "FAILED: %d\n" : "ALL TESTS PASSED\n", failures);
  return failures ? 1 : 0;
}
