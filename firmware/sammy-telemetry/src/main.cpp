#include <Arduino.h>
#include <WiFi.h>
#include "secrets_wifi.h"

// ---------- Settings ----------
const char* ELM_HOST = "192.168.4.26";  // your laptop
const uint16_t ELM_PORT = 35001;        // socat relay: emulator only listens on localhost:35000, so socat forwards 35001 to it
const uint32_t FAST_MS = 1000;          // fast readings (rpm, speed, coolant): every second
const uint32_t SLOW_MS = 30000;         // slow readings + fault codes: every 30 seconds

WiFiClient elm;

// ---------- Talking to the ELM327 ----------

// Send a command and read until the ELM327's '>' prompt.
String sendCommand(const String& cmd, uint32_t timeoutMs = 2000) {
  while (elm.available()) elm.read();   // clear old bytes
  elm.print(cmd + "\r");                // ELM327 expects a carriage return
  String reply;
  uint32_t start = millis();
  while (millis() - start < timeoutMs) {
    if (elm.available()) {
      char c = elm.read();
      if (c == '>') break;                         // reply finished
      reply += (c == '\r' || c == '\n') ? ' ' : c;
    }
  }
  reply.trim();
  return reply;
}

// ---------- Live data (mode 01) ----------

// Ask for any mode 01 PID and collect its data bytes.
// e.g. pid "0D" -> sends "010D", finds "41 0D", reads the bytes after it.
// Returns how many bytes it got (0 = no valid answer).
int readPid(const char* pid, uint8_t* bytes, int maxBytes) {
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

// One row per reading. Names and units match the API's Reading fields.
struct PidSpec {
  const char* name;
  const char* pid;
  int bytes;
  bool slow;                                 // true = read every SLOW_MS, not every pass
  float (*decode)(const uint8_t* b);         // the formula
};

const PidSpec PIDS[] = {
  {"rpm",         "0C", 2, false, [](const uint8_t* b) { return (b[0] * 256 + b[1]) / 4.0f; }},
  {"speed_mph",   "0D", 1, false, [](const uint8_t* b) { return b[0] * 0.621371f; }},
  {"coolant_c",   "05", 1, false, [](const uint8_t* b) { return b[0] - 40.0f; }},
  {"fuel_pct",    "2F", 1, true,  [](const uint8_t* b) { return b[0] * 100.0f / 255; }},
  {"battery_v",   "42", 2, true,  [](const uint8_t* b) { return (b[0] * 256 + b[1]) / 1000.0f; }},
  {"odometer_mi", "A6", 4, true,  [](const uint8_t* b) {
      uint32_t raw = ((uint32_t)b[0] << 24) | ((uint32_t)b[1] << 16) | (b[2] << 8) | b[3];
      return raw / 10.0f * 0.621371f; }},
};

const int PID_COUNT = sizeof(PIDS) / sizeof(PIDS[0]);


// Read any row from the table. NAN = no valid answer.
float readValue(const PidSpec& p) {
  uint8_t b[4];
  return readPid(p.pid, b, p.bytes) == p.bytes ? p.decode(b) : NAN;
}


// ---------- Fault codes (modes 03 and 07) ----------

// Turn a fault code's 2 raw bytes into text, e.g. 04 20 -> "P0420".
String decodeDtc(uint8_t a, uint8_t b) {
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

// "03" = stored codes (check engine light), "07" = pending codes.
int readDtcs(const char* mode, String* out, int maxCodes) {
  return parseDtcs(sendCommand(mode), mode, out, maxCodes);
}

void printCodes(const char* label, String* codes, int n) {
  Serial.printf("%s: %d", label, n);
  for (int i = 0; i < n; i++) Serial.printf(" %s", codes[i].c_str());
  Serial.println();
}


// ---------- Vehicle info (mode 09) ----------

String vin;   // read once at startup; it never changes

// Collect every 2-digit hex byte from a reply, skipping labels like "0:" or "014".
int collectBytes(const String& reply, uint8_t* out, int maxBytes) {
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
// Returns "" if the car doesn't answer.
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

// ---------- Setup: runs once ----------

void setup() {
  Serial.begin(115200);

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  Serial.println("\nWiFi connected: " + WiFi.localIP().toString());

  while (!elm.connect(ELM_HOST, ELM_PORT)) {
    Serial.println("Emulator not reachable, retrying...");
    delay(2000);
  }
  Serial.println("Connected to emulator");

  Serial.println(sendCommand("ATZ"));  // reset, prints the version
  sendCommand("ATE0");                 // echo off
  sendCommand("ATS1");                 // spaces between bytes

  // Self-test: a known reply should decode to P0420 and P0133.
  String codes[8];
  int n = parseDtcs("43 02 04 20 01 33", "03", codes, 8);
  printCodes("self-test", codes, n);

    vin = readVin();
  Serial.println("VIN: " + (vin.length() ? vin : String("not available")));
  
}

// ---------- Loop: runs forever ----------

bool firstPass = true;
uint32_t lastSlow = 0;

void loop() {
  bool slowTurn = firstPass || millis() - lastSlow >= SLOW_MS;

  // Fast rows every pass; slow rows only on a slow turn.
  for (int i = 0; i < PID_COUNT; i++) {
    if (PIDS[i].slow && !slowTurn) continue;
    Serial.printf("%s %.1f | ", PIDS[i].name, readValue(PIDS[i]));
  }
  Serial.println();

  if (slowTurn) {
    String codes[8];
    printCodes("stored codes", codes, readDtcs("03", codes, 8));
    printCodes("pending codes", codes, readDtcs("07", codes, 8));
    lastSlow = millis();
    firstPass = false;
  }

  delay(FAST_MS);
}