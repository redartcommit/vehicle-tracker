#pragma once
#include "gps.h"
#include "vehicle.h"

// Readings go to AWS IoT Core over MQTT. They wait in a queue until AWS has them, so a dead zone doesn't lose data.

void queueReading(const Vehicle& vehicle, const GpsFix& gps, float trackerBatteryVolts);

// Send a few waiting readings, oldest first. False = the connection is down, and what wasn't sent stays in the queue.
bool sendQueuedReadings();
