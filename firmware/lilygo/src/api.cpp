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

// Remove the n oldest readings (they've been handled).
static void dropOldest(int n) {
  for (int i = n; i < backlogCount; i++) backlog[i - n] = backlog[i];
  backlogCount -= n;
}

// POST a JSON body to /telematics. Returns the HTTP status, or negative on a network error.
#include "modem.h"   // add with the other includes; you can delete the WiFiClientSecure and HTTPClient includes

static int postJson(const String& body) {
  String host = String(API_URL).substring(8);   // drop "https://"
  return modemPost(host, "/telematics", body, DEVICE_KEY);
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

    // Send the oldest readings that fit in the modem's 1 KB body limit, as one JSON array
  String body = "[";
  int sent = 0;
  while (sent < backlogCount && body.length() + backlog[sent].length() + 2 < 450) {
    if (sent > 0) body += ",";
    body += backlog[sent++];
  }
  body += "]";

  int status = postJson(body);

  if (status >= 200 && status < 300) dropOldest(sent);        // saved
  else if (status >= 400 && status < 500) dropOldest(sent);   // rejected: retrying won't help
  // anything else: keep them for next time

  Serial.printf("POST %d reading(s) -> %d, %d still waiting\n", sent, status, backlogCount);
  return status;
}