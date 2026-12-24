#include "adapter.h"
#include "obd.h"

// ---------- Asking the car ----------

// Turn reply text like " 2A 0F" into bytes. Long replies are split over lines, with labels like "1:" to skip.
// Short ones (oneLine) never are, so there anything unexpected ends the data.
static int parseBytes(const char* text, uint8_t* bytes, int maxBytes, bool oneLine) {
  int count = 0;
  while (*text && count < maxBytes) {
    int spaces = strspn(text, " ");
    const char* word = text + spaces;
    int length = strcspn(word, " ");
    bool isByte = length == 2 && isxdigit(word[0]) && isxdigit(word[1]);
    if (oneLine && (!isByte || spaces != 1)) break;
    if (isByte) bytes[count++] = strtol(word, nullptr, 16);
    text = word + length;
  }
  return count;
}

// Send a command and collect the data in its answer. Returns how many bytes came back; 0 = no valid answer.
// An answer repeats the command with a 4 in front: "010D" is answered by "41 0D ...", and "03" by "43 ...".
static int ask(const char* command, uint8_t* data, int maxBytes, bool oneLine, uint32_t timeoutMs = 2000) {
  String header = String(" 4") + command[1];
  if (strlen(command) > 2) header += String(" ") + (command + 2);

  String reply = " " + sendToAdapter(command, timeoutMs) + " ";
  int start = reply.indexOf(header + " ");
  if (start < 0) return 0;                   // NO DATA, an error, or the car doesn't support it
  return parseBytes(reply.c_str() + start + header.length(), data, maxBytes, oneLine);
}

// ---------- Live values ----------

const PidSpec PIDS[PID_COUNT] = {
  {"rpm",           "010C", 2, false, [](const uint8_t* bytes) { return (float)((bytes[0] * 256 + bytes[1]) / 4); }},
  {"speed_mph",     "010D", 1, false, [](const uint8_t* bytes) { return bytes[0] * 0.621371f; }},
  {"coolant_c",     "0105", 1, false, [](const uint8_t* bytes) { return bytes[0] - 40.0f; }},
  {"fuel_pct",      "012F", 1, true,  [](const uint8_t* bytes) { return bytes[0] * 100.0f / 255; }},
  {"fuel_rate_gph", "019D", 4, false, [](const uint8_t* bytes) { return (bytes[2] * 256 + bytes[3]) * 0.02f * 3600 / 2800; }},
  {"battery_v",     "0142", 2, true,  [](const uint8_t* bytes) { return (bytes[0] * 256 + bytes[1]) / 1000.0f; }},
  {"odometer_mi",   "01A6", 4, true,  [](const uint8_t* bytes) {
      uint32_t tenthsOfKm = ((uint32_t)bytes[0] << 24) | ((uint32_t)bytes[1] << 16) | (bytes[2] << 8) | bytes[3];
      return tenthsOfKm / 10.0f * 0.621371f; }},
};

float readValue(const PidSpec& pid) {
  uint8_t bytes[4];
  return ask(pid.command, bytes, pid.byteCount, true) == pid.byteCount ? pid.decode(bytes) : NAN;
}

// ---------- Fault codes ----------

// 2 bytes make one code: 04 20 -> "P0420".
static String decodeFaultCode(uint8_t first, uint8_t second) {
  const char system = "PCBU"[first >> 6];   // powertrain, chassis, body or network
  char code[6];
  snprintf(code, sizeof(code), "%c%d%X%02X", system, (first >> 4) & 0x3, first & 0xF, second);
  return code;
}

static int readCodes(const char* command, String* codes, int maxCodes) {
  uint8_t data[64];   // how many codes there are, then the codes
  int length = ask(command, data, sizeof(data), false);

  int count = 0;
  for (int i = 1; i + 1 < length && count < data[0] && count < maxCodes; i += 2) {
    bool isPadding = data[i] == 0 && data[i + 1] == 0;
    if (!isPadding) codes[count++] = decodeFaultCode(data[i], data[i + 1]);
  }
  return count;
}

int readStoredCodes(String* codes, int maxCodes) { return readCodes("03", codes, maxCodes); }
int readPendingCodes(String* codes, int maxCodes) { return readCodes("07", codes, maxCodes); }

// ---------- VIN ----------

String readVin() {
  const int VIN_LENGTH = 17;
  uint8_t data[1 + VIN_LENGTH];   // a counter, then the VIN's characters
  if (ask("0902", data, sizeof(data), false, 3000) != sizeof(data)) return "";

  String vin;
  for (int i = 1; i <= VIN_LENGTH; i++) {
    if (!isalnum(data[i])) return "";
    vin += (char)data[i];
  }
  return vin;
}
