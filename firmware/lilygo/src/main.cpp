#include <Arduino.h>
#include "aws_root_ca.h"
#include "battery.h"
#include "car.h"
#include "config.h"
#include "elm.h"
#include "gps.h"
#include "modem.h"
#include "secrets.h"
#include "uplink.h"

static Car car;
static bool connected = false;   // to AWS IoT Core
static uint32_t lastConnectTry = 0;

// ---------- Connecting to AWS ----------

static bool connectFromScratch() {
  return cellularConnect() && mqttConnect(IOT_ENDPOINT, DEVICE_ID, AWS_ROOT_CA, IOT_CERT, IOT_KEY);
}

// Only tries every RETRY_MS, so the car keeps being read and readings keep queuing in between.
static void reconnectWhenDue() {
  if (millis() - lastConnectTry < RETRY_MS) return;
  lastConnectTry = millis();
  connected = mqttReconnect() || connectFromScratch();
  Serial.println(connected ? "AWS IoT: reconnected" : "AWS IoT: still offline");
}

static void sendOrReconnect() {
  if (!connected) return reconnectWhenDue();
  connected = sendWaiting();
  if (!connected) Serial.println("AWS IoT: connection lost, readings will wait");
}

// ---------- Readings ----------

// About one a second while the car is in use, one a minute while it's parked,
// and one right away when the OBD adapter comes or goes.
static bool readingDue(const GpsFix& gps) {
  static uint32_t lastReading = 0;
  static bool wasReachable = false;

  bool inUse = car.isActive() || (!car.reachable && gps.isMoving());
  bool intervalPassed = millis() - lastReading >= (inUse ? SEND_ACTIVE_MS : SEND_PARKED_MS);
  bool adapterChanged = car.reachable != wasReachable;
  wasReachable = car.reachable;
  if (!intervalPassed && !adapterChanged) return false;
  lastReading = millis();
  return true;
}

static void printPosition(const GpsFix& gps) {
  if (gps.valid) Serial.printf("GPS %.6f, %.6f at %s\n", gps.lat, gps.lon, gps.time.c_str());
  else Serial.println("GPS: no fix yet");
}

// ---------- The program ----------

void setup() {
  Serial.begin(115200);
  elmBegin();
  modemPowerOn();
  gpsOn();
  connected = connectFromScratch();
  lastConnectTry = millis();
  Serial.println(connected ? "AWS IoT: connected" : "AWS IoT: FAILED, will keep trying");
}

void loop() {
  updateCar(car);
  GpsFix gps = readGps();
  printPosition(gps);

  if (readingDue(gps)) {
    if (gps.valid) queueReading(car, gps, readBattery());
    else Serial.println("Not sending: waiting for GPS fix");   // the API needs a position
  }
  sendOrReconnect();

  delay(FAST_MS);
}
