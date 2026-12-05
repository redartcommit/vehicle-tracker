#pragma once
#include <Arduino.h>

// Talking to the ELM327 (the OBD-II adapter, or the emulator on the laptop).

// Connect to the ELM327 and set it up (reset, echo off, spaces on).
void elmConnect();

// Call at the top of loop(): reconnects if the ELM327 stopped answering.
void elmKeepAlive();

// Send a command and return the reply, read until the '>' prompt.
String sendCommand(const String& cmd, uint32_t timeoutMs = 2000);
