#include <Arduino.h>
#include <WiFi.h>
#include "secrets_wifi.h"
#include "config.h"
#include "elm.h"
#include "obd.h"
#include "modem.h"
#include "gps.h"

String vin;   // read once at startup; it never changes

void printCodes(const char* label, String* codes, int n) {
  Serial.printf("%s: %d", label, n);
  for (int i = 0; i < n; i++) Serial.printf(" %s", codes[i].c_str());
  Serial.println();
}

// ---------- Setup: runs once on startup ----------

void setup() {
  Serial.begin(115200);

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  Serial.println("\nWiFi connected: " + WiFi.localIP().toString());

  elmConnect();

  // Self-test: a known reply should decode to P0420 and P0133.
  String codes[8];
  int n = parseDtcs("43 02 04 20 01 33", "03", codes, 8);
  printCodes("self-test", codes, n);

  vin = readVin();
  Serial.println("VIN: " + (vin.length() ? vin : String("not available")));

  modemPowerOn();
  gpsOn();
  Serial.println("Modem ready, waiting for GPS fix...");
}

// ---------- Loop: runs forever ----------

bool firstPass = true;
uint32_t lastSlow = 0;

void loop() {
  elmKeepAlive();   // reconnect first if the ELM stopped answering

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

  GpsFix gps = readGps();
  if (gps.valid) Serial.printf("GPS %.6f, %.6f at %s\n", gps.lat, gps.lon, gps.ts.c_str());
  else Serial.println("GPS: no fix yet");

  delay(FAST_MS);
}
