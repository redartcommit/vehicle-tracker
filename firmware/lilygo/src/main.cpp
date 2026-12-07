#include <Arduino.h>
#include <WiFi.h>
#include "secrets_wifi.h"
#include "config.h"
#include "elm.h"
#include "obd.h"
#include "modem.h"
#include "gps.h"
#include "api.h"
#include "aws_root_ca.h"
#include "secrets.h"
#include "secrets_iot.h"


String vin;   // read once at startup; it never changes
bool iotUp = false;   // true once the board is connected to AWS IoT Core

void printCodes(const char* label, String* codes, int n) {
  Serial.printf("%s: %d", label, n);
  for (int i = 0; i < n; i++) Serial.printf(" %s", codes[i].c_str());
  Serial.println();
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

  // 1. Network first. None of this needs the car, so the tracker comes online before the ELM answers.
  modemPowerOn();
  gpsOn();
  bool cell = cellularConnect();
  Serial.println(cell ? "Cellular: connected" : "Cellular: FAILED");
  if (cell) Serial.println(modemLoadCaCert(AWS_ROOT_CA) ? "CA loaded on modem" : "CA load FAILED");
  iotUp = cell && mqttConnect(IOT_ENDPOINT, DEVICE_ID, IOT_CERT, IOT_KEY);
  Serial.println(iotUp ? "AWS IoT: connected" : "AWS IoT: FAILED");

  // 2. Then the car.
  elmConnect();
  vin = readVin();
  Serial.println("VIN: " + (vin.length() ? vin : String("not available")));
}

// ---------- Loop: runs forever ----------

bool firstPass = true;
uint32_t lastSlow = 0;
uint32_t lastSend = 0;

float values[16];       // latest value per PIDS row (slow rows keep their last value)
String faults[8];       // latest stored fault codes
int faultCount = 0;

void loop() {
  elmKeepAlive();   // reconnect first if the ELM stopped answering

  bool slowTurn = firstPass || millis() - lastSlow >= SLOW_MS;

  // Fast rows every pass; slow rows only on a slow turn.
  for (int i = 0; i < PID_COUNT; i++) {
    if (PIDS[i].slow && !slowTurn) continue;
    values[i] = readValue(PIDS[i]);
    Serial.printf("%s %.1f | ", PIDS[i].name, values[i]);
  }
  Serial.println();

  if (slowTurn) {
    faultCount = readDtcs("03", faults, 8);
    printCodes("stored codes", faults, faultCount);
    String pending[8];
    printCodes("pending codes", pending, readDtcs("07", pending, 8));
    lastSlow = millis();
    firstPass = false;
  }

  GpsFix gps = readGps();
  if (gps.valid) Serial.printf("GPS %.6f, %.6f at %s\n", gps.lat, gps.lon, gps.ts.c_str());
  else Serial.println("GPS: no fix yet");

  // Every 15 s, send what we have. No GPS fix = nothing to send (lat/lon are required).
  if (millis() - lastSend >= SEND_MS) {
    lastSend = millis();
    if (gps.valid) sendReading(gps, values, faults, faultCount);
    else Serial.println("Not sending: waiting for GPS fix");
  }

  delay(FAST_MS);
}