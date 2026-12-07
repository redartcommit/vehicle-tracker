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

// Load Amazon's root CA onto the modem so its HTTPS can verify AWS. Call once after cellularConnect().
bool modemLoadCaCert(const char* pem);

// HTTPS POST through the modem. Returns the HTTP status, or negative if it never got an answer.
int modemPost(const String& host, const char* path, const String& body, const char* deviceKey);

// Connect to AWS IoT Core over MQTT with this board's certificate. Call after modemLoadCaCert().
bool mqttConnect(const char* endpoint, const char* clientId, const char* cert, const char* key);

// Publish one message on an open MQTT connection.
bool mqttPublish(const char* topic, const String& message);