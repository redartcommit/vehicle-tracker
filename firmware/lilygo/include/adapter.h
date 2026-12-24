#pragma once
#include <Arduino.h>

// The OBD-II adapter plugged into the car (an ELM327 over Bluetooth), or its emulator on the laptop (over WiFi).

// Call once in setup(). Only the emulator needs it, to join WiFi.
void startAdapter();

// Call every pass. True while the adapter is answering.
// If it isn't, this looks for it again now and then, and lets the loop carry on in between.
bool adapterReady();

// Returns the adapter's reply, or "" if it didn't answer.
String sendToAdapter(const String& command, uint32_t timeoutMs = 2000);
