#pragma once
#include <Arduino.h>
#include "gps.h"

// Readings go to AWS IoT Core over MQTT, on sammy/<device>/readings.
// queueReading adds one to the waiting list; sendWaiting publishes them, oldest first.

// Build one reading and add it to the waiting list.
// values[] lines up with the PIDS table. carLink = is the OBD adapter answering? batteryV = the board's own battery.
void queueReading(const GpsFix& gps, const float* values, const String* faults, int faultCount, bool carLink, float batteryV);

// Publish a few waiting readings. Returns false if a publish failed (the connection is down).
// Anything not sent stays in the list for next time.
bool sendWaiting();