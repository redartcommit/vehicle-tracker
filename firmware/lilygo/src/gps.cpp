#include "config.h"
#include "modem.h"
#include "gps.h"

void gpsOn() {
  sendAT("AT+SGPIO=0,4,1,1");   // power the GPS antenna (LilyGO board wiring)
  sendAT("AT+CGNSPWR=1");
}

bool GpsFix::isMoving() const { return speedMph > GPS_MOVING_SPEED_MPH; }

// The modem answers:
//   +CGNSINF: 1,1,20261204203800.000,27.767600,-82.640300,12.3,45.6,...
//             on,fix,UTC time,       lat,      lon,       altitude,km/h,...
GpsFix readGps() {
  GpsFix gps;
  String reply = sendAT("AT+CGNSINF");
  int start = reply.indexOf("+CGNSINF: ");
  if (start < 0) return gps;

  int hasFix = 0;
  char digits[15] = "";   // 20261204203800
  float kmh = 0;
  int found = sscanf(reply.c_str() + start, "+CGNSINF: %*d,%d,%14[0-9].%*[0-9],%lf,%lf,%*f,%f",
                     &hasFix, digits, &gps.lat, &gps.lon, &kmh);
  if (found < 4 || hasFix != 1) return gps;

  char time[21];
  snprintf(time, sizeof(time), "%.4s-%.2s-%.2sT%.2s:%.2s:%.2sZ",
           digits, digits + 4, digits + 6, digits + 8, digits + 10, digits + 12);
  gps.time = time;
  gps.speedMph = kmh * 0.621371f;
  gps.valid = true;
  return gps;
}
