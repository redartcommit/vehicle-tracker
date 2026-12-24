#pragma once
#include <Arduino.h>

// Talking to the ELM327 (the OBD-II adapter, or the emulator on the laptop).

// Call once in setup(). Only the desk emulator needs it, to join WiFi.
void elmBegin();

// Call every pass. True while the ELM327 is answering.
// If it isn't, this looks for it again every ELM_RETRY_MS and lets the loop carry on in between.
bool elmReady();

// Send a command and return the reply, read until the '>' prompt.
String sendCommand(const String& cmd, uint32_t timeoutMs = 2000);
