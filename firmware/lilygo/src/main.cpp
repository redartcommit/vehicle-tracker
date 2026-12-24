#include <Arduino.h>
#include <WiFi.h>
#include "secrets_wifi.h"
#include "config.h"
#include "elm.h"
#include "obd.h"
#include "modem.h"
#include "gps.h"
#include "battery.h"
#include "uplink.h"
#include "aws_root_ca.h"
#include "secrets.h"


String vin;              // read each time the OBD adapter connects
bool iotUp = false;      // true while the board is connected to AWS IoT Core
uint32_t lastRetry = 0;  // when we last tried to reconnect

void printCodes(const char* label, String* codes, int n) {
  Serial.printf("%s: %d", label, n);
  for (int i = 0; i < n; i++) Serial.printf(" %s", codes[i].c_str());
  Serial.println();
}

// ---------- Getting online ----------

// Join the cell network and connect to AWS IoT Core. Runs at startup, and again if a reconnect isn't enough.
bool goOnline() {
  if (!cellularConnect()) return false;
  if (!modemLoadCaCert(AWS_ROOT_CA)) { Serial.println("CA load FAILED"); return false; }
  return mqttConnect(IOT_ENDPOINT, DEVICE_ID, IOT_CERT, IOT_KEY);
}

// After a drop: reopen MQTT, and if that fails, start over from the cell network.
// Only every RETRY_MS, so the car keeps getting read (and readings keep queuing) in between.
void reconnect() {
  if (millis() - lastRetry < RETRY_MS) return;
  lastRetry = millis();
  iotUp = mqttReconnect() || goOnline();
  Serial.println(iotUp ? "AWS IoT: reconnected" : "AWS IoT: still offline");
}

// ---------- Setup: runs once on startup ----------

void setup() {
  Serial.begin(115200);

  if (!ELM_USE_BLE) {
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    Serial.print("Connecting to WiFi");
    while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
    Serial.println("\nWiFi connected: " + WiFi.localIP().toString());
  }

  // Network first. The car comes next, in loop(): it isn't waited for here, so the tracker works even without it.
  modemPowerOn();
  gpsOn();
  iotUp = goOnline();
  lastRetry = millis();
  Serial.println(iotUp ? "AWS IoT: connected" : "AWS IoT: FAILED, will keep trying");
}

// ---------- Loop: runs forever ----------

bool firstPass = true;
uint32_t lastSlow = 0;
uint32_t lastQueued = 0;

float values[16];       // latest value per PIDS row (slow rows keep their last value)
String faults[8];       // latest stored fault codes
int faultCount = 0;
bool carLink = false;   // is the OBD adapter answering?
bool vinRead = false;   // has this car told us its VIN yet?

// The latest value of one PIDS row, by name. NAN if the car hasn't answered.
float latest(const char* name) {
  for (int i = 0; i < PID_COUNT; i++) if (strcmp(PIDS[i].name, name) == 0) return values[i];
  return NAN;
}

// Ask the car for everything: fast rows every pass; slow rows, fault codes and VIN only on a slow turn.
void readCar() {
  bool slowTurn = firstPass || millis() - lastSlow >= SLOW_MS;

  for (int i = 0; i < PID_COUNT; i++) {
    if (PIDS[i].slow && !slowTurn) continue;
    values[i] = readValue(PIDS[i]);
    Serial.printf("%s %.1f | ", PIDS[i].name, values[i]);
  }
  Serial.println();
  if (!slowTurn) return;

  // With the ignition off the car doesn't answer. That isn't "no faults", so keep the codes we have.
  if (!isnan(latest("rpm"))) {
    faultCount = readDtcs("03", faults, 8);
    printCodes("stored codes", faults, faultCount);
    String pending[8];
    printCodes("pending codes", pending, readDtcs("07", pending, 8));
  }
  if (!vinRead) {
    String answer = readVin();
    if (answer.length()) { vin = answer; vinRead = true; Serial.println("VIN: " + vin); }
  }
  lastSlow = millis();
  firstPass = false;
}

void loop() {
  bool wasLinked = carLink;
  carLink = elmReady();
  if (carLink && !wasLinked) { firstPass = true; vinRead = false; }   // just connected: read everything, and check which car this is
  if (carLink) readCar();
  else for (float& v : values) v = NAN;   // can't reach the car, so nothing we have is current

  GpsFix gps = readGps();
  if (gps.valid) Serial.printf("GPS %.6f, %.6f at %s\n", gps.lat, gps.lon, gps.ts.c_str());
  else Serial.println("GPS: no fix yet");

  // Queue a reading: about once a second while the engine runs or the car moves, once a minute when parked.
  // No GPS fix = nothing to send (lat/lon are required).
  bool active = latest("rpm") > 0 || latest("speed_mph") > DRIVING_MPH   // NAN (car not answering) counts as parked...
                || (!carLink && gps.speedMph > GPS_MOVING_MPH);          // ...unless GPS says it's moving
  bool linkChanged = carLink != wasLinked;                               // say so right away
  if (linkChanged || millis() - lastQueued >= (active ? SEND_ACTIVE_MS : SEND_PARKED_MS)) {
    lastQueued = millis();
    if (gps.valid) queueReading(gps, values, faults, faultCount, carLink, readBattery());
    else Serial.println("Not sending: waiting for GPS fix");
  }

  // Publish what's waiting. A failed publish means the connection dropped.
  if (iotUp) {
    iotUp = sendWaiting();
    if (!iotUp) Serial.println("AWS IoT: connection lost, readings will wait");
  } else {
    reconnect();
  }

  delay(FAST_MS);
}