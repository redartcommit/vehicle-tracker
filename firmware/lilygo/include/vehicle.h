#pragma once
#include <Arduino.h>
#include "obd.h"

const int MAX_FAULT_CODES = 8;

// What we know about the car right now.
struct Vehicle {
  bool reachable = false;      // is the OBD adapter answering?
  float values[PID_COUNT];     // one per PIDS row. NAN = not known right now
  String faultCodes[MAX_FAULT_CODES];
  int faultCount = 0;
  String vin;

  bool isActive() const;       // engine running or moving
};

// Call every pass. Reconnects to the adapter when needed, then reads whatever is due.
void updateVehicle(Vehicle& vehicle);
