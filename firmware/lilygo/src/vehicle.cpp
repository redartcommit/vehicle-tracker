#include "adapter.h"
#include "config.h"
#include "vehicle.h"

static void printCodes(const char* label, const String* codes, int count) {
  Serial.printf("%s: %d", label, count);
  for (int i = 0; i < count; i++) Serial.printf(" %s", codes[i].c_str());
  Serial.println();
}

static void readValues(Vehicle& vehicle, bool includeSlow) {
  for (int i = 0; i < PID_COUNT; i++) {
    if (PIDS[i].isSlow && !includeSlow) continue;
    vehicle.values[i] = readValue(PIDS[i]);
    Serial.printf("%s %.1f | ", PIDS[i].name, vehicle.values[i]);
  }
  Serial.println();
}

static void readFaultCodes(Vehicle& vehicle) {
  vehicle.faultCount = readStoredCodes(vehicle.faultCodes, MAX_FAULT_CODES);
  printCodes("stored codes", vehicle.faultCodes, vehicle.faultCount);

  String pendingCodes[MAX_FAULT_CODES];
  int pendingCount = readPendingCodes(pendingCodes, MAX_FAULT_CODES);
  printCodes("pending codes", pendingCodes, pendingCount);
}

static bool learnVin(Vehicle& vehicle) {
  String vin = readVin();
  if (vin.length() == 0) return false;
  vehicle.vin = vin;
  Serial.println("VIN: " + vin);
  return true;
}

static void forgetValues(Vehicle& vehicle) {
  for (float& value : vehicle.values) value = NAN;
}

bool Vehicle::isActive() const {
  return values[RPM] > 0 || values[SPEED_MPH] > MOVING_SPEED_MPH;   // comparing with NAN is false, so "unknown" counts as parked
}

void updateVehicle(Vehicle& vehicle) {
  static uint32_t lastSlowReadAt = 0;
  static bool vinConfirmed = false;

  bool wasReachable = vehicle.reachable;
  vehicle.reachable = adapterReady();
  if (!vehicle.reachable) return forgetValues(vehicle);

  bool justConnected = !wasReachable;
  if (justConnected) vinConfirmed = false;   // the adapter may be in a different car now

  bool slowReadDue = justConnected || millis() - lastSlowReadAt >= SLOW_READ_INTERVAL_MS;
  readValues(vehicle, slowReadDue);
  if (!slowReadDue) return;

  bool ignitionOn = !isnan(vehicle.values[RPM]);
  if (ignitionOn) readFaultCodes(vehicle);   // with it off there's no answer, which isn't the same as no faults
  if (!vinConfirmed) vinConfirmed = learnVin(vehicle);
  lastSlowReadAt = millis();
}
