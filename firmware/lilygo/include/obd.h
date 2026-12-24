#pragma once
#include <Arduino.h>

// Reading the car over OBD-II: live values (mode 01), fault codes (mode 03/07) and VIN (mode 09).

// The live values, in the same order as the PIDS table.
enum { RPM, SPEED_MPH, COOLANT_C, FUEL_PCT, FUEL_RATE_GPH, BATTERY_V, ODOMETER_MI, PID_COUNT };

struct PidSpec {
  const char* name;                       // matches the API's Reading field
  const char* command;
  int byteCount;
  bool isSlow;                            // read every SLOW_READ_INTERVAL_MS instead of every pass
  float (*decode)(const uint8_t* bytes);
};

extern const PidSpec PIDS[PID_COUNT];

// NAN = the car didn't answer.
float readValue(const PidSpec& pid);

// Codes the car has stored (the check engine light), and ones it has seen but not confirmed. Both return how many.
int readStoredCodes(String* codes, int maxCodes);
int readPendingCodes(String* codes, int maxCodes);

// "" = the car didn't answer.
String readVin();
