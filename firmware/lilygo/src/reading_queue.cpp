#include <ArduinoJson.h>
#include "config.h"
#include "modem.h"
#include "reading_queue.h"
#include "secrets.h"

static const char READINGS_TOPIC[] = "sammy/" DEVICE_ID "/readings";   // the only topic AWS lets this board publish to

// ---------- The queue ----------
// A ring: the oldest reading is at oldestIndex, and new ones go after the last, wrapping around at the end.

static const int MAX_QUEUED = 100;       // under 2 minutes of driving. When it's full, the oldest reading goes
static const int MAX_SENT_PER_PASS = 5;  // so catching up never holds up reading the car
static String queued[MAX_QUEUED];
static int oldestIndex = 0;
static int queuedCount = 0;

static void addToQueue(const String& message) {
  queued[(oldestIndex + queuedCount) % MAX_QUEUED] = message;
  queuedCount++;
}

static void removeOldest() {
  queued[oldestIndex] = String();
  oldestIndex = (oldestIndex + 1) % MAX_QUEUED;
  queuedCount--;
}

// ---------- Readings ----------

// The API checks this shape: see Reading in api/app/logic/readings.py.
static String toJson(const Vehicle& vehicle, const GpsFix& gps, float trackerBatteryVolts) {
  JsonDocument reading;
  reading["device_id"] = DEVICE_ID;
  reading["ts"] = gps.time;
  reading["lat"] = gps.lat;
  reading["lon"] = gps.lon;
  for (int i = 0; i < PID_COUNT; i++) {
    bool isKnown = !isnan(vehicle.values[i]);
    if (isKnown) reading[PIDS[i].name] = vehicle.values[i];
    else reading[PIDS[i].name] = nullptr;
  }
  JsonArray faultCodes = reading["fault_codes"].to<JsonArray>();
  for (int i = 0; i < vehicle.faultCount; i++) faultCodes.add(vehicle.faultCodes[i]);

  reading["car_link"] = vehicle.reachable;
  if (!vehicle.reachable && gps.isMoving()) reading["speed_mph"] = gps.speedMph;

  bool onBattery = !isnan(trackerBatteryVolts);
  reading["on_battery"] = onBattery;
  if (onBattery) reading["tracker_battery_v"] = round(trackerBatteryVolts * 100) / 100;
  if (vehicle.vin.length()) reading["vin"] = vehicle.vin;

  String json;
  serializeJson(reading, json);
  return json;
}

void queueReading(const Vehicle& vehicle, const GpsFix& gps, float trackerBatteryVolts) {
  if (queuedCount == MAX_QUEUED) removeOldest();
  addToQueue(toJson(vehicle, gps, trackerBatteryVolts));
}

bool sendQueuedReadings() {
  if (queuedCount == 0) return true;

  bool connected = true;
  int sentCount = 0;
  while (connected && queuedCount > 0 && sentCount < MAX_SENT_PER_PASS) {
    connected = mqttPublish(READINGS_TOPIC, queued[oldestIndex]);
    if (connected) { removeOldest(); sentCount++; }
  }
  Serial.printf("MQTT: sent %d, %d waiting\n", sentCount, queuedCount);
  return connected;
}
