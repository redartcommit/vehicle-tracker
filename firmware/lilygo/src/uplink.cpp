#include <ArduinoJson.h>
#include "config.h"
#include "secrets.h"   // DEVICE_ID (made by provision_device.py)
#include "obd.h"
#include "modem.h"
#include "uplink.h"
extern String vin;   // read once at startup in main.cpp

// ---------- Waiting list ----------
// Readings wait here until AWS has them, so a dead zone doesn't lose data.

static const int MAX_BACKLOG = 100;   // 5 minutes of driving at one every 3 s; when full, the oldest goes
static const int PER_PASS = 5;        // publish at most this many per loop pass, so catching up never stalls the car readings
static String backlog[MAX_BACKLOG];
static int backlogCount = 0;

// Remove the n oldest readings (they've been sent).
static void dropOldest(int n) {
  for (int i = n; i < backlogCount; i++) backlog[i - n] = backlog[i];
  backlogCount -= n;
}

// Add a reading to the waiting list. If it's full, drop the oldest.
static void addToBacklog(const String& reading) {
  if (backlogCount == MAX_BACKLOG) dropOldest(1);
  backlog[backlogCount++] = reading;
}

// ---------- Sending ----------

void queueReading(const GpsFix& gps, const float* values, const String* faults, int faultCount, bool carLink, float batteryV) {
  // Build the JSON reading, the same shape the API's Reading model checks
  JsonDocument doc;
  doc["device_id"] = DEVICE_ID;
  doc["ts"] = gps.ts;
  doc["lat"] = gps.lat;
  doc["lon"] = gps.lon;
  for (int i = 0; i < PID_COUNT; i++) {
    if (isnan(values[i])) doc[PIDS[i].name] = nullptr;
    else doc[PIDS[i].name] = values[i];
  }
  JsonArray codes = doc["fault_codes"].to<JsonArray>();
  for (int i = 0; i < faultCount; i++) codes.add(faults[i]);
  doc["car_link"] = carLink;
  if (!carLink && gps.speedMph > GPS_MOVING_MPH) doc["speed_mph"] = gps.speedMph;   // the car can't say how fast it's going, but GPS can
  doc["on_battery"] = !isnan(batteryV);
  if (!isnan(batteryV)) doc["tracker_battery_v"] = round(batteryV * 100) / 100;
  if (vin.length() == 17) doc["vin"] = vin;   // only send a complete VIN

  String reading;
  serializeJson(doc, reading);
  addToBacklog(reading);
}

bool sendWaiting() {
  if (backlogCount == 0) return true;

  // One message per reading. The policy only lets this board publish on its own topic.
  String topic = String("sammy/") + DEVICE_ID + "/readings";
  int want = min(backlogCount, PER_PASS);
  int sent = 0;
  while (sent < want && mqttPublish(topic.c_str(), backlog[sent])) sent++;

  dropOldest(sent);
  Serial.printf("MQTT: sent %d, %d waiting\n", sent, backlogCount);
  return sent == want;   // stopped early = a publish failed
}