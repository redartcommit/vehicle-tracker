#pragma once
#include <Arduino.h>
#include "gps.h"

// POST one reading to /telematics.
// values[] lines up with the PIDS table. Returns the HTTP status (202 = saved),
// or a negative number if the request never got through.
int sendReading(const GpsFix& gps, const float* values, const String* faults, int faultCount);