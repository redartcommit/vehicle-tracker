#include "elm.h"
#include "obd.h"

// ---------- Live data (mode 01) ----------

// Ask for any mode 01 PID and collect its data bytes.
// e.g. pid "0D" -> sends "010D", finds "41 0D", reads the bytes after it.
// Returns how many bytes it got (0 = no valid answer).
static int readPid(const char* pid, uint8_t* bytes, int maxBytes) {
  String reply = sendCommand(String("01") + pid);
  String header = String("41 ") + pid;
  int i = reply.indexOf(header);
  if (i < 0) return 0;                       // NO DATA, error, or unsupported
  i += header.length();

  int count = 0;
  while (count < maxBytes && i + 3 <= (int)reply.length()
         && reply[i] == ' ' && isxdigit(reply[i + 1]) && isxdigit(reply[i + 2])) {
    bytes[count++] = strtol(reply.substring(i + 1, i + 3).c_str(), nullptr, 16);
    i += 3;                                  // each byte is " XX"
  }
  return count;
}

const PidSpec PIDS[] = {
  {"rpm", "0C", 2, false, [](const uint8_t* b) { return (float)((b[0] * 256 + b[1]) / 4); }},
  {"speed_mph",   "0D", 1, false, [](const uint8_t* b) { return b[0] * 0.621371f; }},
  {"coolant_c",   "05", 1, false, [](const uint8_t* b) { return b[0] - 40.0f; }},
  {"fuel_pct",    "2F", 1, true,  [](const uint8_t* b) { return b[0] * 100.0f / 255; }},
  {"fuel_rate_gph", "9D", 4, false, [](const uint8_t* b) { return (b[2] * 256 + b[3]) * 0.02f * 3600 / 2800; }},
  {"battery_v",   "42", 2, true,  [](const uint8_t* b) { return (b[0] * 256 + b[1]) / 1000.0f; }},
  {"odometer_mi", "A6", 4, true,  [](const uint8_t* b) {
      uint32_t raw = ((uint32_t)b[0] << 24) | ((uint32_t)b[1] << 16) | (b[2] << 8) | b[3];
      return raw / 10.0f * 0.621371f; }},
};

const int PID_COUNT = sizeof(PIDS) / sizeof(PIDS[0]);

float readValue(const PidSpec& p) {
  uint8_t b[4];
  return readPid(p.pid, b, p.bytes) == p.bytes ? p.decode(b) : NAN;
}

// ---------- Fault codes (modes 03 and 07) ----------

// Turn a fault code's 2 raw bytes into text, e.g. 04 20 -> "P0420".
static String decodeDtc(uint8_t a, uint8_t b) {
  // The 4 possible first letters: Powertrain, Chassis, Body, Network
  const char letters[] = {'P', 'C', 'B', 'U'};
  // fixed 6-slot character array: room for 5 characters plus the end marker.
  char code[6];
  // Build the code text from the bits: 1 letter, then 4 digits
  snprintf(code, sizeof(code), "%c%d%X%X%X",
           letters[a >> 6], (a >> 4) & 0x3, a & 0xF, b >> 4, b & 0xF);
  return String(code);
}

// takes the ELM's whole reply to a fault code request and pulls out every code in it. "43 02 04 20 01 33".
// On CAN cars, the byte after the header is how many codes follow.
int parseDtcs(const String& reply, const char* mode, String* out, int maxCodes) {
  String header = String("4") + mode[1];     // 03 -> 43, 07 -> 47
  uint8_t bytes[64];
  int n = 0, i = 0;
  bool started = false;
  while (i < (int)reply.length() && n < 64) {
    int sp = reply.indexOf(' ', i);
    if (sp < 0) sp = reply.length();
    String tok = reply.substring(i, sp);
    i = sp + 1;
    // skip anything that isn't a 2-digit hex byte: "0:", "00A", "SEARCHING..."
    if (tok.length() != 2 || !isxdigit(tok[0]) || !isxdigit(tok[1])) continue;
    if (!started) { started = tok.equalsIgnoreCase(header); continue; }
    bytes[n++] = strtol(tok.c_str(), nullptr, 16);
  }
  if (!started || n == 0) return 0;

  int count = 0;
  for (int k = 1; k + 1 < n && count < bytes[0] && count < maxCodes; k += 2) {
    if (bytes[k] == 0 && bytes[k + 1] == 0) continue;   // padding, not a code
    out[count++] = decodeDtc(bytes[k], bytes[k + 1]);
  }
  return count;
}

int readDtcs(const char* mode, String* out, int maxCodes) {
  return parseDtcs(sendCommand(mode), mode, out, maxCodes);
}

// ---------- Vehicle info (mode 09) ----------

// Collect every 2-digit hex byte from a reply, skipping labels like "0:" or "014".
static int collectBytes(const String& reply, uint8_t* out, int maxBytes) {
  int n = 0, i = 0;
  while (i < (int)reply.length() && n < maxBytes) {
    int sp = reply.indexOf(' ', i);
    if (sp < 0) sp = reply.length();
    String tok = reply.substring(i, sp);
    i = sp + 1;
    if (tok.length() != 2 || !isxdigit(tok[0]) || !isxdigit(tok[1])) continue;
    out[n++] = strtol(tok.c_str(), nullptr, 16);
  }
  return n;
}

// Read the VIN with "0902". It's 17 characters, so the car splits it over lines:
//   014
//   0: 49 02 01 57 31 4B
//   1: 41 46 34 47 42 33 4E
//   2: 52 30 36 30 33 35 30
// After "49 02" and a counter byte, each byte is one ASCII character (57 = 'W').
String readVin() {
  uint8_t bytes[32];
  int n = collectBytes(sendCommand("0902", 3000), bytes, 32);

  // Find the "49 02" header
  for (int k = 0; k + 1 < n; k++) {
    if (bytes[k] == 0x49 && bytes[k + 1] == 0x02) {
      int start = k + 3;                     // skip 49, 02 and the counter byte
      if (start + 17 > n) return "";         // not all 17 characters came back

      // Turn each byte into its character
      String result;
      for (int j = start; j < start + 17; j++) {
        if (!isalnum(bytes[j])) return "";   // a VIN is only letters and numbers
        result += (char)bytes[j];
      }
      return result;
    }
  }
  return "";
}
