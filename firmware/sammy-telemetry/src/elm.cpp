#include <WiFi.h>
#include "config.h"
#include "elm.h"

static WiFiClient elm;   // the connection to the ELM327
static int missed = 0;   // replies in a row that came back empty

// Connect and make sure the ELM327 actually answers. Keeps trying until it does.
void elmConnect() {
  while (true) {
    elm.stop();   // drop any old connection first
    if (elm.connect(ELM_HOST, ELM_PORT)) {
      String version = sendCommand("ATZ", 3000);   // reset, replies with its version
      if (version.indexOf("ELM") >= 0) {
        Serial.println("Connected to ELM: " + version);
        sendCommand("ATE0");                       // echo off
        sendCommand("ATS1");                       // spaces between bytes
        missed = 0;
        return;
      }
      Serial.println("ELM didn't answer, retrying...");
    } else {
      Serial.println("ELM not reachable, retrying...");
    }
    delay(2000);
  }
}

// Call at the top of loop(): reconnect if the connection dropped
// or 3 replies in a row came back empty.
void elmKeepAlive() {
  if (!elm.connected() || missed >= 3) {
    Serial.println("ELM connection lost, reconnecting...");
    elmConnect();
  }
}

// Send a command and read until the ELM327's '>' prompt.
String sendCommand(const String& cmd, uint32_t timeoutMs) {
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
  missed = reply.length() ? 0 : missed + 1;   // count empty replies in a row
  return reply;
}
