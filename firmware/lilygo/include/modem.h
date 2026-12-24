#pragma once
#include <Arduino.h>

// The SIM7000G modem: the cell network, and MQTT to AWS IoT Core. gps.h uses it for GPS.

// Turn the modem on (skips the power key if it's already on).
void modemPowerOn();

// Send an AT command and return the reply, read until OK or ERROR.
String sendAT(const String& command, uint32_t timeoutMs = 2000);

// Check the SIM, join the LTE-M network and open a data connection.
// Prints each step. Returns true if the modem got an IP address.
bool cellularConnect();

// Connect to AWS IoT Core over MQTT with this board's certificate. Call after cellularConnect().
bool mqttConnect(const char* endpoint, const char* clientId, const char* rootCa, const char* certificate, const char* privateKey);

// Publish one message on an open MQTT connection.
bool mqttPublish(const char* topic, const String& message);

// Reopen the MQTT connection after a drop. Only works after mqttConnect() has run once.
bool mqttReconnect();
