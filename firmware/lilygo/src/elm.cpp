#include <WiFi.h>
#include <NimBLEDevice.h>
#include "config.h"
#include "secrets_wifi.h"
#include "elm.h"

static int missed = 0;   // replies in a row that came back empty

// ---------- WiFi link (emulator at the desk) ----------

static WiFiClient elm;

void elmBegin() {
  if (ELM_USE_BLE) return;
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  Serial.println("\nWiFi connected: " + WiFi.localIP().toString());
}

// ---------- BLE link (real adapter in the car) ----------
// Service FFF0: we write commands to FFF2, replies arrive as notifications on FFF1.

static NimBLEClient* bleClient = nullptr;
static NimBLERemoteCharacteristic* bleWrite = nullptr;

// Replies arrive in small chunks from the Bluetooth task. They go into this
// ring buffer, and sendCommand reads them out the same way it reads WiFi.
static char rxBuf[512];
static volatile int rxHead = 0, rxTail = 0;

static void onNotify(NimBLERemoteCharacteristic*, uint8_t* data, size_t len, bool) {
  for (size_t i = 0; i < len; i++) {
    int next = (rxHead + 1) % sizeof(rxBuf);
    if (next == rxTail) return;   // buffer full: drop the rest
    rxBuf[rxHead] = data[i];
    rxHead = next;
  }
}

static bool bleOpen() {
  if (!bleClient) {
    NimBLEDevice::init("");
    bleClient = NimBLEDevice::createClient();
  }
  if (bleClient->isConnected()) bleClient->disconnect();

  // Scan 5 seconds for the adapter by name
  NimBLEScan* scan = NimBLEDevice::getScan();
  scan->setActiveScan(true);
  NimBLEScanResults results = scan->getResults(5000);
  const NimBLEAdvertisedDevice* found = nullptr;
  for (int i = 0; i < results.getCount(); i++) {
    if (results.getDevice(i)->getName() == ELM_BLE_NAME) { found = results.getDevice(i); break; }
  }
  if (!found || !bleClient->connect(found)) return false;

  // Find the service and its two characteristics, then turn on notifications
  NimBLERemoteService* svc = bleClient->getService("FFF0");
  if (!svc) return false;
  NimBLERemoteCharacteristic* notifyChar = svc->getCharacteristic("FFF1");
  bleWrite = svc->getCharacteristic("FFF2");
  if (!notifyChar || !bleWrite) return false;
  return notifyChar->subscribe(true, onNotify);
}

// ---------- One "link" API, whichever transport is in use ----------

static bool linkOpen() {
  if (ELM_USE_BLE) return bleOpen();
  elm.stop();
  return elm.connect(ELM_HOST, ELM_PORT);
}

static bool linkConnected() {
  return ELM_USE_BLE ? (bleClient && bleClient->isConnected()) : elm.connected();
}

static int linkAvailable() {
  if (!ELM_USE_BLE) return elm.available();
  return (rxHead - rxTail + sizeof(rxBuf)) % sizeof(rxBuf);
}

static char linkRead() {
  if (!ELM_USE_BLE) return elm.read();
  char c = rxBuf[rxTail];
  rxTail = (rxTail + 1) % sizeof(rxBuf);
  return c;
}

static void linkWrite(const String& s) {
  if (!ELM_USE_BLE) { elm.print(s); return; }
  bleWrite->writeValue((const uint8_t*)s.c_str(), s.length(), false);
}

// ---------- Talking to the ELM327 ----------

// One try at connecting: open the link, and make sure the ELM327 actually answers.
static bool elmConnect() {
  if (!linkOpen()) { Serial.println("ELM not reachable"); return false; }
  String version = sendCommand("ATZ", 3000);   // reset, replies with its version
  if (version.indexOf("ELM") < 0) { Serial.println("ELM didn't answer"); return false; }

  Serial.println("Connected to ELM: " + version);
  sendCommand("ATE0");                         // echo off
  sendCommand("ATS1");                         // spaces between bytes
  sendCommand("ATSP0");                        // pick the car's protocol automatically
  sendCommand("0100", 8000);                   // first request: give it time to find the protocol
  missed = 0;
  return true;
}

bool elmReady() {
  static bool ready = false;
  static uint32_t lastTry = 0;

  if (ready && linkConnected() && missed < 3) return true;
  if (ready) Serial.println("ELM connection lost");
  ready = false;

  if (lastTry && millis() - lastTry < ELM_RETRY_MS) return false;
  ready = elmConnect();
  lastTry = millis();
  return ready;
}

// Send a command and read until the ELM327's '>' prompt.
String sendCommand(const String& cmd, uint32_t timeoutMs) {
  if (!linkConnected()) { missed++; return ""; }   // no link: don't sit waiting for an answer
  while (linkAvailable()) linkRead();   // clear old bytes
  linkWrite(cmd + "\r");                // ELM327 expects a carriage return
  String reply;
  uint32_t start = millis();
  while (millis() - start < timeoutMs) {
    if (!linkAvailable()) { delay(1); continue; }   // rest instead of spinning: it saves battery
    char c = linkRead();
    if (c == '>') break;                            // reply finished
    reply += (c == '\r' || c == '\n') ? ' ' : c;
  }
  reply.trim();
  missed = reply.length() ? 0 : missed + 1;   // count empty replies in a row
  return reply;
}
