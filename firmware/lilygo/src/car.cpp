#include "config.h"
#include "elm.h"
#include "car.h"

static void printCodes(const char* label, const String* codes, int count) {
  Serial.printf("%s: %d", label, count);
  for (int i = 0; i < count; i++) Serial.printf(" %s", codes[i].c_str());
  Serial.println();
}

static void readValues(Car& car, bool includeSlow) {
  for (int i = 0; i < PID_COUNT; i++) {
    if (PIDS[i].slow && !includeSlow) continue;
    car.values[i] = readValue(PIDS[i]);
    Serial.printf("%s %.1f | ", PIDS[i].name, car.values[i]);
  }
  Serial.println();
}

static void readFaultCodes(Car& car) {
  car.faultCount = readStoredCodes(car.faultCodes, MAX_FAULT_CODES);
  printCodes("stored codes", car.faultCodes, car.faultCount);

  String pending[MAX_FAULT_CODES];
  printCodes("pending codes", pending, readPendingCodes(pending, MAX_FAULT_CODES));
}

bool Car::isActive() const {
  return values[RPM] > 0 || values[SPEED_MPH] > DRIVING_MPH;   // comparing with NAN is false, so "unknown" counts as parked
}

void updateCar(Car& car) {
  static uint32_t lastSlowRead = 0;
  static bool vinConfirmed = false;

  bool wasReachable = car.reachable;
  car.reachable = elmReady();
  if (!car.reachable) {
    for (float& value : car.values) value = NAN;
    return;
  }

  bool justConnected = !wasReachable;
  if (justConnected) vinConfirmed = false;   // the adapter may be in a different car now

  bool slowReadDue = justConnected || millis() - lastSlowRead >= SLOW_MS;
  readValues(car, slowReadDue);
  if (!slowReadDue) return;

  bool ignitionOn = !isnan(car.values[RPM]);
  if (ignitionOn) readFaultCodes(car);       // with it off there's no answer, which isn't the same as no faults
  if (!vinConfirmed) {
    String vin = readVin();
    vinConfirmed = vin.length() > 0;
    if (vinConfirmed) { car.vin = vin; Serial.println("VIN: " + vin); }
  }
  lastSlowRead = millis();
}
