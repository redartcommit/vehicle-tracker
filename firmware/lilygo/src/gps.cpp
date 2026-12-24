#include "modem.h"
#include "gps.h"

void gpsOn() {
  sendAT("AT+SGPIO=0,4,1,1");   // power the GPS antenna (LilyGO board wiring)
  sendAT("AT+CGNSPWR=1");       // turn on the GPS engine
}

// The reply looks like:
//   +CGNSINF: 1,1,20261204203800.000,27.767600,-82.640300,12.3,45.6,...
//             run,fix,UTC time,       lat,      lon,      altitude,km/h,...
GpsFix readGps() {
  GpsFix fix = {false, 0, 0, 0, ""};
  String reply = sendAT("AT+CGNSINF");
  int i = reply.indexOf("+CGNSINF: ");
  if (i < 0) return fix;
  String data = reply.substring(i + 10);

  // Split the first 5 comma-separated fields
  String field[7];
  for (int k = 0; k < 7; k++) {
    int comma = data.indexOf(',');
    if (comma < 0) return fix;
    field[k] = data.substring(0, comma);
    data = data.substring(comma + 1);
  }
  if (field[1] != "1") return fix;   // no fix yet

  // "20261204203800.000" -> "2026-12-04T20:38:00Z"
  String t = field[2];
  fix.ts = t.substring(0, 4) + "-" + t.substring(4, 6) + "-" + t.substring(6, 8) + "T" +
           t.substring(8, 10) + ":" + t.substring(10, 12) + ":" + t.substring(12, 14) + "Z";
  fix.lat = field[3].toDouble();
  fix.lon = field[4].toDouble();
  fix.speedMph = field[6].toFloat() * 0.621371f;   // the modem gives km/h
  fix.valid = true;
  return fix;
}
