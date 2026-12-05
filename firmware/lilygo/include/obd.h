#pragma once
#include <Arduino.h>

// Reading the car: live data (mode 01), fault codes (03/07) and VIN (09).

// One row per reading. Names and units match the API's Reading fields.
struct PidSpec {
  const char* name;
  const char* pid;
  int bytes;
  bool slow;                                 // true = read every SLOW_MS, not every pass
  float (*decode)(const uint8_t* b);         // the formula to turn the raw bytes into a float
};

extern const PidSpec PIDS[];   // the table, in obd.cpp
extern const int PID_COUNT;    // how many rows it has

// Read any row from the table. NAN = no valid answer.
float readValue(const PidSpec& p);

// Pull every fault code out of a mode 03/07 reply. Returns how many it found.
int parseDtcs(const String& reply, const char* mode, String* out, int maxCodes);

// "03" = stored codes (check engine light), "07" = pending codes.
int readDtcs(const char* mode, String* out, int maxCodes);

// Read the 17-character VIN. Returns "" if the car doesn't answer.
String readVin();
