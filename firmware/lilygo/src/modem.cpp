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

bool cellularConnect() {
  // 1. Is the SIM there and unlocked?
  String sim = sendAT("AT+CPIN?");
  Serial.println("SIM: " + sim);
  if (sim.indexOf("READY") < 0) return false;

  // 2. Use LTE-M (what this modem is built for) and Hologram's APN
  sendAT("AT+CNMP=38");                          // LTE only
  sendAT("AT+CMNB=1");                           // Cat-M (LTE-M)
  sendAT("AT+CGDCONT=1,\"IP\",\"hologram\"");    // the APN

  // 3. Wait to join the network (up to ~3 minutes the first time)
  Serial.print("Joining network");
  bool joined = false;
  for (int i = 0; i < 90 && !joined; i++) {
    String reg = sendAT("AT+CEREG?");
    // ",1" = home network, ",5" = roaming (normal for Hologram)
    joined = reg.indexOf(",1") >= 0 || reg.indexOf(",5") >= 0;
    if (!joined) { Serial.print("."); delay(2000); }
  }
  Serial.println(joined ? " joined" : " failed");
  if (!joined) return false;

  Serial.println("Signal: " + sendAT("AT+CSQ"));     // +CSQ: 15,99 -> first number 0-31, higher is better
  Serial.println("Carrier: " + sendAT("AT+COPS?"));  // which network it joined

  // 4. Open the data connection and show the IP the network gave us
  sendAT("AT+CNACT=1,\"hologram\"", 10000);
  delay(3000);
  String ip = sendAT("AT+CNACT?");
  Serial.println("Data: " + ip);                     // +CNACT: 1,"10.x.x.x" = connected
  return ip.indexOf("+CNACT: 1") >= 0;
}
