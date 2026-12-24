#include <Arduino.h>
#include "config.h"
#include "battery.h"

float readBattery() {
  // One reading jumps around a little, so average a few.
  uint32_t total = 0;
  for (int i = 0; i < 16; i++) total += analogReadMilliVolts(BATTERY_PIN);
  float volts = total / 16.0f * 2 / 1000;   // two resistors on the board halve the voltage before the pin

  return volts < 1.0f ? NAN : volts;        // on USB the pin reads almost nothing
}