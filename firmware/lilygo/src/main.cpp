#include <Arduino.h>
#include "adapter.h"
#include "aws_root_ca.h"
#include "battery.h"
#include "config.h"
#include "gps.h"
#include "modem.h"
#include "reading_queue.h"
#include "secrets.h"
#include "vehicle.h"

static Vehicle vehicle;
static bool connectedToAws = false;
static uint32_t lastConnectTryAt = 0;

// ---------- Connecting to AWS ----------

static bool connectFromScratch() {
  return cellularConnect() && mqttConnect(IOT_ENDPOINT, DEVICE_ID, AWS_ROOT_CA, IOT_CERT, IOT_KEY);
}

// Only tries now and then, so the car keeps being read and readings keep queuing in between.
static void reconnectWhenDue() {
  if (millis() - lastConnectTryAt < RECONNECT_INTERVAL_MS) return;
  lastConnectTryAt = millis();
  connectedToAws = mqttReconnect() || connectFromScratch();
  Serial.println(connectedToAws ? "AWS IoT: reconnected" : "AWS IoT: still offline");
}

static void sendOrReconnect() {
  if (!connectedToAws) return reconnectWhenDue();
  connectedToAws = sendQueuedReadings();
  if (!connectedToAws) Serial.println("AWS IoT: connection lost, readings will wait");
}

// ---------- Readings ----------

// Often while the car is in use, rarely while it's parked, and right away when it stops or the OBD adapter comes or goes.
static bool readingDue(const GpsFix& gps) {
  static uint32_t lastReadingAt = 0;
  static bool wasReachable = false;
  static bool lastSentInUse = false;
  static int passesNotInUse = 0;

  bool inUse = vehicle.isActive() || (!vehicle.reachable && gps.isMoving());
  passesNotInUse = inUse ? 0 : passesNotInUse + 1;
  bool justStopped = lastSentInUse && passesNotInUse >= PASSES_TO_CONFIRM_STOP;

  uint32_t interval = inUse ? ACTIVE_READING_INTERVAL_MS : PARKED_READING_INTERVAL_MS;
  bool intervalPassed = millis() - lastReadingAt >= interval;
  bool adapterChanged = vehicle.reachable != wasReachable;
  wasReachable = vehicle.reachable;
  if (!intervalPassed && !adapterChanged && !justStopped) return false;
  lastReadingAt = millis();
  if (gps.valid) lastSentInUse = inUse;   // without a fix nothing is sent, so a stop is still news on the next pass
  return true;
}

static void printPosition(const GpsFix& gps) {
  if (gps.valid) Serial.printf("GPS %.6f, %.6f at %s\n", gps.lat, gps.lon, gps.time.c_str());
  else Serial.println("GPS: no fix yet");
}

// ---------- The program ----------

void setup() {
  Serial.begin(115200);
  startAdapter();
  modemPowerOn();
  gpsOn();
  connectedToAws = connectFromScratch();
  lastConnectTryAt = millis();
  Serial.println(connectedToAws ? "AWS IoT: connected" : "AWS IoT: FAILED, will keep trying");
}

void loop() {
  updateVehicle(vehicle);
  GpsFix gps = readGps();
  printPosition(gps);

  if (readingDue(gps)) {
    if (gps.valid) queueReading(vehicle, gps, readBatteryVolts());
    else Serial.println("Not sending: waiting for GPS fix");   // the API needs a position
  }
  sendOrReconnect();

  delay(LOOP_PAUSE_MS);
}
