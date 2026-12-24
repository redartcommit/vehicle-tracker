#pragma once
#include "car.h"
#include "gps.h"

// Readings go to AWS IoT Core over MQTT. They wait in a list until AWS has them, so a dead zone doesn't lose data.

void queueReading(const Car& car, const GpsFix& gps, float trackerBatteryVolts);

// Publish a few waiting readings, oldest first. False = the connection is down; what wasn't sent stays in the list.
bool sendWaiting();
