#include "config.h"
#include "modem.h"

static HardwareSerial& modem = Serial1;   // the serial line wired to the modem

// Send an AT command and read until the modem says OK or ERROR.
String sendAT(const String& cmd, uint32_t timeoutMs) {
  while (modem.available()) modem.read();   // clear old bytes
  modem.print(cmd + "\r\n");
  String reply;
  uint32_t start = millis();
  while (millis() - start < timeoutMs) {
    while (modem.available()) reply += (char)modem.read();
    if (reply.indexOf("OK") >= 0 || reply.indexOf("ERROR") >= 0) break;
  }
  reply.trim();
  return reply;
}

// Turn the modem on. If it already answers (still on from before a re-flash),
// skip the power key, because pressing it again would turn it OFF.
void modemPowerOn() {
  modem.begin(115200, SERIAL_8N1, MODEM_RX, MODEM_TX);
  if (sendAT("AT", 1000).indexOf("OK") >= 0) return;   // already on

  pinMode(MODEM_PWR, OUTPUT);
  digitalWrite(MODEM_PWR, HIGH);   // press the power key...
  delay(1000);
  digitalWrite(MODEM_PWR, LOW);    // ...and let go

  for (int i = 0; i < 20; i++) {   // wait up to ~30 s for it to boot
    if (sendAT("AT", 1000).indexOf("OK") >= 0) return;
    delay(500);
  }
  Serial.println("Modem not responding");
}
