// Host-side test for the DHT11 manual temperature/humidity command parser.
//
// Covers firmware/gateway/temp_measure.h: strict JSON parsing of the
// "measure_temp" command, request-id shape, TTL bounds and the one-at-a-time
// queue (offer / take / finish / expiry).
//
// Build (ArduinoJson include dir must contain ArduinoJson.h):
//   clang++ -std=c++17 -I firmware/test/policy_stubs -I firmware/gateway \
//           -I "$ARDUINOJSON_INCLUDE" firmware/test/temp_measure_host_test.cpp \
//           -o temp-measure-host-test
#include "temp_measure.h"

#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>

static const char* kGoodId = "temp-0123456789abcdef0123456789abcdef";

static bool parse(const std::string& payload, roztash::TempMeasureCommand& out,
                  const char*& error) {
  return roztash::parseTempMeasureCommand(payload.data(), payload.size(), out, error);
}

static void valid_command() {
  roztash::TempMeasureCommand cmd;
  const char* error = nullptr;
  const std::string payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"") +
                              kGoodId + "\",\"ttl_s\":10}";
  assert(parse(payload, cmd, error));
  assert(error == nullptr);
  assert(std::strcmp(cmd.request_id, kGoodId) == 0);
  assert(cmd.ttl_ms == 10000);
  assert(!cmd.expired(0));
  assert(cmd.expired(10000));
}

static void request_id_shape() {
  roztash::TempMeasureCommand cmd;
  const char* error = nullptr;
  // Wrong prefix (the HR/manual measure prefix must not be accepted).
  std::string payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"measure-") +
                        "0123456789abcdef0123456789abcdef\",\"ttl_s\":10}";
  assert(!parse(payload, cmd, error));
  assert(error && std::strcmp(error, "invalid_request_id") == 0);

  // Non-hex characters are rejected.
  payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"temp-") +
            "0123456789abcdef0123456789abcdeg\",\"ttl_s\":10}";
  assert(!parse(payload, cmd, error));

  // Uppercase hex is rejected (the bridge always emits lowercase).
  payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"temp-") +
            "0123456789ABCDEF0123456789abcdef\",\"ttl_s\":10}";
  assert(!parse(payload, cmd, error));
}

static void strict_shape() {
  roztash::TempMeasureCommand cmd;
  const char* error = nullptr;
  // Unknown extra field.
  std::string payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"") +
                        kGoodId + "\",\"ttl_s\":10,\"extra\":1}";
  assert(!parse(payload, cmd, error));
  assert(error && std::strcmp(error, "unexpected_fields") == 0);

  // Missing ttl_s.
  payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"") + kGoodId + "\"}";
  assert(!parse(payload, cmd, error));

  // Wrong action.
  payload = std::string("{\"action\":\"measure_hr\",\"request_id\":\"") + kGoodId +
            "\",\"ttl_s\":10}";
  assert(!parse(payload, cmd, error));
  assert(error && std::strcmp(error, "invalid_action") == 0);

  // Trailing garbage after the object.
  payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"") + kGoodId +
            "\",\"ttl_s\":10}junk";
  assert(!parse(payload, cmd, error));

  // Two objects.
  payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"") + kGoodId +
            "\",\"ttl_s\":10}{}";
  assert(!parse(payload, cmd, error));

  // TTL out of bounds.
  payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"") + kGoodId +
            "\",\"ttl_s\":0}";
  assert(!parse(payload, cmd, error));
  assert(error && std::strcmp(error, "invalid_ttl") == 0);
  payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"") + kGoodId +
            "\",\"ttl_s\":61}";
  assert(!parse(payload, cmd, error));

  // Empty payload / oversized payload.
  assert(!parse("", cmd, error));
  assert(!parse(std::string(2048, ' '), cmd, error));
}

static void action_detection() {
  const std::string good = std::string("{\"action\":\"measure_temp\",\"request_id\":\"") +
                           kGoodId + "\",\"ttl_s\":10}";
  assert(roztash::isTempMeasureAction(good.data(), good.size()));
  const std::string other = "{\"action\":\"vibrate\",\"request_id\":\"x\"}";
  assert(!roztash::isTempMeasureAction(other.data(), other.size()));
}

static void queue_semantics() {
  roztash::TempMeasureQueue queue;
  roztash::TempMeasureCommand cmd;
  const char* error = nullptr;
  const std::string payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"") +
                              kGoodId + "\",\"ttl_s\":1}";
  assert(parse(payload, cmd, error));

  // Nothing pending -> take fails.
  assert(!queue.take(0, cmd));

  assert(queue.offer(cmd, 100));
  assert(queue.pending());

  // A second request while one is queued/active is rejected.
  assert(!queue.offer(cmd, 100));

  roztash::TempMeasureCommand taken;
  assert(queue.take(200, taken));
  assert(queue.active());
  assert(std::strcmp(taken.request_id, kGoodId) == 0);

  // While active, no new request is accepted.
  assert(!queue.offer(cmd, 200));

  queue.finish();
  assert(!queue.active());
  assert(queue.offer(cmd, 300));
}

static void expiry() {
  roztash::TempMeasureQueue queue;
  roztash::TempMeasureCommand cmd;
  const char* error = nullptr;
  const std::string payload = std::string("{\"action\":\"measure_temp\",\"request_id\":\"") +
                              kGoodId + "\",\"ttl_s\":1}";
  assert(parse(payload, cmd, error));
  assert(queue.offer(cmd, 1000));
  roztash::TempMeasureCommand taken;
  // Expired before it was taken -> dropped, never becomes active.
  assert(!queue.take(2000, taken));
  assert(!queue.active());
  assert(queue.offer(cmd, 2000));
}

int main() {
  valid_command();
  request_id_shape();
  strict_shape();
  action_detection();
  queue_semantics();
  expiry();
  std::printf("OK - temp_measure host tests passed\n");
  return 0;
}
