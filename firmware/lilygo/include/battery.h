#pragma once

// The board's own 18650 battery, not the car's.

// NAN while the board is on USB power, because it can't measure the battery then.
float readBatteryVolts();
