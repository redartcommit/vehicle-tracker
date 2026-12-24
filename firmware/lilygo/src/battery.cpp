#include <Arduino.h>
#include "battery.h"
#include "config.h"

static const int SAMPLES = 16;                 // one reading jumps around a little, so average a few
static const float VOLTAGE_DIVIDER = 2;        // two resistors on the board halve the voltage before the pin
static const float LOWEST_REAL_VOLTS = 1.0;    // on USB the pin reads almost nothing

float readBatteryVolts() {
  uint32_t totalMillivolts = 0;
  for (int i = 0; i < SAMPLES; i++) totalMillivolts += analogReadMilliVolts(BATTERY_PIN);
  float volts = totalMillivolts / (float)SAMPLES * VOLTAGE_DIVIDER / 1000;
  return volts < LOWEST_REAL_VOLTS ? NAN : volts;
}
