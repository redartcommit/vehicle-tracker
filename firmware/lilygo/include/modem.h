#pragma once
#include <Arduino.h>

// The SIM7000G modem: GPS now, cellular later.

// Turn the modem on (skips the power key if it's already on).
void modemPowerOn();

// Send an AT command and return the reply, read until OK or ERROR.
String sendAT(const String& cmd, uint32_t timeoutMs = 2000);

// Check the SIM, join the LTE-M network and open a data connection.
// Prints each step. Returns true if the modem got an IP address.
bool cellularConnect();