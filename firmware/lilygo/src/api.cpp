#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include "secrets.h"       // DEVICE_ID, DEVICE_KEY (made by provision_device.py)
#include "secrets_api.h"   // API_URL
#include "obd.h"
#include "api.h"
#include "aws_root_ca.h"

// ---------- Offline buffer ----------

static const int MAX_BACKLOG = 40;   // 10 minutes of readings at one every 15 s
static String backlog[MAX_BACKLOG];  // readings not yet confirmed by the API
static int backlogCount = 0;

// Add a reading to the waiting list. If it's full, drop the oldest.
static void addToBacklog(const String& reading) {
  if (backlogCount == MAX_BACKLOG) {
    for (int i = 1; i < MAX_BACKLOG; i++) backlog[i - 1] = backlog[i];
    backlogCount--;
  }
  backlog[backlogCount++] = reading;
}

// POST a JSON body to /telematics. Returns the HTTP status, or negative on a network error.
static int postJson(const String& body) {
  WiFiClientSecure tls;
  tls.setCACert(AWS_ROOT_CA);   // only trust servers signed by Amazon's root CA
  HTTPClient http;
  http.begin(tls, String(API_URL) + "/telematics");
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Key", DEVICE_KEY);
  int status = http.POST(body);
  http.end();
  return status;
}

int sendReading(const GpsFix& gps, const float* values, const String* faults, int faultCount) {
  // Build the JSON reading 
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
  doc["on_battery"] = false;

  String reading;
  serializeJson(doc, reading);
  addToBacklog(reading);

  // Send everything not yet confirmed, as one JSON array: [ {...}, {...} ]
  String body = "[";
  for (int i = 0; i < backlogCount; i++) {
    if (i > 0) body += ",";
    body += backlog[i];
  }
  body += "]";

  int sent = backlogCount;
  int status = postJson(body);   // TEMP TEST: pretend the first 3 sends fail

  if (status >= 200 && status < 300) backlogCount = 0;        // saved: clear the list
  else if (status >= 400 && status < 500) backlogCount = 0;   // API rejected it: retrying won't help
  // anything else (no network, AWS error): keep them for next time

  Serial.printf("POST %d reading(s) -> %d, %d still waiting\n", sent, status, backlogCount);
  return status;
}