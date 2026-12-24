#include <ArduinoJson.h>
#include "config.h"
#include "secrets.h"
#include "modem.h"
#include "uplink.h"

static const char TOPIC[] = "sammy/" DEVICE_ID "/readings";   // the only topic AWS lets this board publish to

// ---------- The waiting list ----------
// A ring: the oldest reading is at `oldest`, and new ones go after the last, wrapping around at the end.

static const int MAX_WAITING = 100;     // under 2 minutes of driving. When it's full, the oldest reading goes
static const int MAX_PER_PASS = 5;      // so catching up never holds up reading the car
static String waiting[MAX_WAITING];
static int oldest = 0;
static int waitingCount = 0;

static void removeOldest() {
  waiting[oldest] = String();
  oldest = (oldest + 1) % MAX_WAITING;
  waitingCount--;
}

// ---------- Readings ----------

// The API's Reading model checks this shape.
static String toJson(const Car& car, const GpsFix& gps, float trackerBatteryVolts) {
  JsonDocument reading;
  reading["device_id"] = DEVICE_ID;
  reading["ts"] = gps.time;
  reading["lat"] = gps.lat;
  reading["lon"] = gps.lon;
  for (int i = 0; i < PID_COUNT; i++) {
    if (isnan(car.values[i])) reading[PIDS[i].name] = nullptr;
    else reading[PIDS[i].name] = car.values[i];
  }
  JsonArray faultCodes = reading["fault_codes"].to<JsonArray>();
  for (int i = 0; i < car.faultCount; i++) faultCodes.add(car.faultCodes[i]);

  reading["car_link"] = car.reachable;
  if (!car.reachable && gps.isMoving()) reading["speed_mph"] = gps.speedMph;

  bool onBattery = !isnan(trackerBatteryVolts);
  reading["on_battery"] = onBattery;
  if (onBattery) reading["tracker_battery_v"] = round(trackerBatteryVolts * 100) / 100;
  if (car.vin.length()) reading["vin"] = car.vin;

  String json;
  serializeJson(reading, json);
  return json;
}

void queueReading(const Car& car, const GpsFix& gps, float trackerBatteryVolts) {
  if (waitingCount == MAX_WAITING) removeOldest();
  waiting[(oldest + waitingCount) % MAX_WAITING] = toJson(car, gps, trackerBatteryVolts);
  waitingCount++;
}

bool sendWaiting() {
  if (waitingCount == 0) return true;

  bool connected = true;
  int sent = 0;
  while (connected && waitingCount > 0 && sent < MAX_PER_PASS) {
    connected = mqttPublish(TOPIC, waiting[oldest]);
    if (connected) { removeOldest(); sent++; }
  }
  Serial.printf("MQTT: sent %d, %d waiting\n", sent, waitingCount);
  return connected;
}
