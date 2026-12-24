#pragma once
#include <Arduino.h>

// GPS from the SIM7000G modem.

struct GpsFix {
  bool valid;
  double lat;
  double lon;
  float speedMph;
  String ts;   // UTC, ISO 8601, like the API's ts: 2026-12-04T20:38:00Z
};

// Power the GPS antenna and start the GPS engine. Call after modemPowerOn().
void gpsOn();

// Ask for the latest fix. valid = false until the GPS has one.
GpsFix readGps();
