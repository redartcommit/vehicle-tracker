#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include "secrets.h"       // DEVICE_ID, DEVICE_KEY (made by provision_device.py)
#include "secrets_api.h"   // API_URL
#include "obd.h"
#include "api.h"
#include "aws_root_ca.h"

int sendReading(const GpsFix& gps, const float* values, const String* faults, int faultCount) {
  // Build the JSON reading: same fields as the API's Reading model
  JsonDocument doc;
  doc["device_id"] = DEVICE_ID;
  doc["ts"] = gps.ts;
  doc["lat"] = gps.lat;
  doc["lon"] = gps.lon;

  // One field per row in the PIDS table; no reading -> null
  for (int i = 0; i < PID_COUNT; i++) {
    if (isnan(values[i])) doc[PIDS[i].name] = nullptr;
    else doc[PIDS[i].name] = values[i];
  }

  JsonArray codes = doc["fault_codes"].to<JsonArray>();
  for (int i = 0; i < faultCount; i++) codes.add(faults[i]);
  doc["on_battery"] = false;   // real value comes later

  String body;
  serializeJson(doc, body);

  // POST it over HTTPS with the device key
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