#include <WiFi.h>
#include <NimBLEDevice.h>
#include "adapter.h"
#include "config.h"
#include "secrets_wifi.h"

static const int MAX_UNANSWERED = 3;   // after this many in a row, the adapter counts as gone
static int unansweredInARow = 0;

// ---------- The emulator, over WiFi ----------

static WiFiClient emulator;

void startAdapter() {
  if (USE_BLUETOOTH_ADAPTER) return;
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  Serial.println("\nWiFi connected: " + WiFi.localIP().toString());
}

// ---------- The real adapter, over Bluetooth ----------

static const char ADAPTER_SERVICE[] = "FFF0";
static const char REPLIES_CHARACTERISTIC[] = "FFF1";
static const char COMMANDS_CHARACTERISTIC[] = "FFF2";
static const uint32_t SCAN_MS = 5000;

static NimBLEClient* bluetooth = nullptr;
static NimBLERemoteCharacteristic* commands = nullptr;

// Replies arrive in small chunks on the Bluetooth task and wait here until the main program reads them.
// A ring: new characters go in at writeIndex, and the oldest one is at readIndex.
static char received[512];
static volatile int writeIndex = 0, readIndex = 0;

static void onReplyChunk(NimBLERemoteCharacteristic*, uint8_t* chunk, size_t length, bool) {
  for (size_t i = 0; i < length; i++) {
    int nextIndex = (writeIndex + 1) % sizeof(received);
    bool isFull = nextIndex == readIndex;
    if (isFull) return;
    received[writeIndex] = chunk[i];
    writeIndex = nextIndex;
  }
}

static const NimBLEAdvertisedDevice* findByName(const NimBLEScanResults& nearby, const char* name) {
  for (int i = 0; i < nearby.getCount(); i++) {
    if (nearby.getDevice(i)->getName() == name) return nearby.getDevice(i);
  }
  return nullptr;
}

static bool openBluetooth() {
  if (!bluetooth) {
    NimBLEDevice::init("");
    bluetooth = NimBLEDevice::createClient();
  }
  if (bluetooth->isConnected()) bluetooth->disconnect();

  NimBLEScan* scan = NimBLEDevice::getScan();
  scan->setActiveScan(true);
  NimBLEScanResults nearby = scan->getResults(SCAN_MS);
  const NimBLEAdvertisedDevice* adapter = findByName(nearby, ADAPTER_BLUETOOTH_NAME);
  if (!adapter || !bluetooth->connect(adapter)) return false;

  NimBLERemoteService* service = bluetooth->getService(ADAPTER_SERVICE);
  if (!service) return false;
  NimBLERemoteCharacteristic* replies = service->getCharacteristic(REPLIES_CHARACTERISTIC);
  commands = service->getCharacteristic(COMMANDS_CHARACTERISTIC);
  if (!replies || !commands) return false;
  return replies->subscribe(true, onReplyChunk);
}

// ---------- One connection, whichever of the two it is ----------

static bool openConnection() {
  if (USE_BLUETOOTH_ADAPTER) return openBluetooth();
  emulator.stop();
  return emulator.connect(EMULATOR_HOST, EMULATOR_PORT);
}

static bool isConnected() {
  if (USE_BLUETOOTH_ADAPTER) return bluetooth && bluetooth->isConnected();
  return emulator.connected();
}

static bool hasReceived() {
  if (USE_BLUETOOTH_ADAPTER) return writeIndex != readIndex;
  return emulator.available();
}

static char readCharacter() {
  if (!USE_BLUETOOTH_ADAPTER) return emulator.read();
  char character = received[readIndex];
  readIndex = (readIndex + 1) % sizeof(received);
  return character;
}

static void writeText(const String& text) {
  if (USE_BLUETOOTH_ADAPTER) commands->writeValue((const uint8_t*)text.c_str(), text.length(), false);
  else emulator.print(text);
}

// ---------- Commands ----------

String sendToAdapter(const String& command, uint32_t timeoutMs) {
  if (!isConnected()) { unansweredInARow++; return ""; }
  while (hasReceived()) readCharacter();   // a late reply to an earlier command must not be mistaken for this one's
  writeText(command + "\r");

  String reply;
  uint32_t startedAt = millis();
  while (millis() - startedAt < timeoutMs) {
    if (!hasReceived()) { delay(1); continue; }   // rest instead of spinning: it saves battery
    char character = readCharacter();
    bool replyFinished = character == '>';
    if (replyFinished) break;
    bool isLineBreak = character == '\r' || character == '\n';
    reply += isLineBreak ? ' ' : character;
  }
  reply.trim();
  unansweredInARow = reply.length() ? 0 : unansweredInARow + 1;
  return reply;
}

static bool connectAdapter() {
  if (!openConnection()) { Serial.println("OBD adapter not reachable"); return false; }
  String version = sendToAdapter("ATZ", 3000);   // reset. It answers with its version, like "ELM327 v1.5"
  if (version.indexOf("ELM") < 0) { Serial.println("OBD adapter didn't answer"); return false; }

  Serial.println("Connected to the OBD adapter: " + version);
  sendToAdapter("ATE0");         // don't repeat commands back
  sendToAdapter("ATS1");         // put spaces between bytes
  sendToAdapter("ATSP0");        // work out the car's protocol automatically
  sendToAdapter("0100", 8000);   // the first request takes longer, while it finds that protocol
  unansweredInARow = 0;
  return true;
}

bool adapterReady() {
  static bool ready = false;
  static uint32_t lastTryAt = 0;

  if (ready && isConnected() && unansweredInARow < MAX_UNANSWERED) return true;
  if (ready) Serial.println("Lost the OBD adapter");
  ready = false;

  bool triedRecently = lastTryAt && millis() - lastTryAt < ADAPTER_RETRY_INTERVAL_MS;
  if (triedRecently) return false;
  ready = connectAdapter();
  lastTryAt = millis();
  return ready;
}
