#pragma once
#include <Arduino.h>

// GPS from the SIM7000G modem.

struct GpsFix {
  bool valid = false;
  double lat = 0;
  double lon = 0;
  float speedMph = 0;
  String time;   // UTC, like 2026-12-04T20:38:00Z

  bool isMoving() const;
};

// Call after modemPowerOn().
void gpsOn();

// valid = false until the GPS has a fix.
GpsFix readGps();
