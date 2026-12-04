#include <Arduino.h>
#include <WiFi.h>
#include "secrets_wifi.h"

const char* ELM_HOST = "192.168.4.26";  // your laptop
const uint16_t ELM_PORT = 35001;        // socat relay: emulator only listens on localhost:35000, so socat forwards 35001 to it

WiFiClient elm;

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

// Ask for RPM and decode "41 0C A B" -> (A*256 + B) / 4
int readRpm() {
  String r = sendCommand("010C");
  int i = r.indexOf("41 0C");
  if (i < 0) return -1;                            // no valid answer
  int a = strtol(r.substring(i + 6, i + 8).c_str(), nullptr, 16);
  int b = strtol(r.substring(i + 9, i + 11).c_str(), nullptr, 16);
  return (a * 256 + b) / 4;
}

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
}

void loop() {
  Serial.printf("RPM: %d\n", readRpm());
  delay(1000);
}