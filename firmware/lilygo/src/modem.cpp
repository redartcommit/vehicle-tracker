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

// Read from the modem until `text` shows up or time runs out. Returns everything read.
static String waitFor(const char* text, uint32_t timeoutMs) {
  String got;
  uint32_t start = millis();
  while (millis() - start < timeoutMs) {
    while (modem.available()) got += (char)modem.read();
    if (got.indexOf(text) >= 0 || got.indexOf("ERROR") >= 0) break;
  }
  return got;
}

bool modemLoadCaCert(const char* pem) {
  // Write the certificate into the modem's file system
  sendAT("AT+CFSINIT");
  modem.print("AT+CFSWFILE=3,\"awsroot.pem\",0," + String(strlen(pem)) + ",10000\r\n");
  if (waitFor("DOWNLOAD", 5000).indexOf("DOWNLOAD") < 0) { sendAT("AT+CFSTERM"); return false; }
  modem.print(pem);
  bool written = waitFor("OK", 10000).indexOf("OK") >= 0;
  sendAT("AT+CFSTERM");
  if (!written) return false;

  // Turn it into a CA the modem's TLS can use
  return sendAT("AT+CSSLCFG=\"convert\",2,\"awsroot.pem\"").indexOf("OK") >= 0;
}



// Write a text file into the modem's file system. Call between AT+CFSINIT and AT+CFSTERM.
static bool writeFile(const char* name, const char* text) {
  modem.print(String("AT+CFSWFILE=3,\"") + name + "\",0," + strlen(text) + ",10000\r\n");
  if (waitFor("DOWNLOAD", 5000).indexOf("DOWNLOAD") < 0) return false;
  modem.print(text);
  return waitFor("OK", 10000).indexOf("OK") >= 0;
}

bool mqttConnect(const char* endpoint, const char* clientId, const char* cert, const char* key) {
  // 1. Put this board's certificate and private key on the modem, and pair them up
  sendAT("AT+CFSINIT");
  bool saved = writeFile("device.crt", cert) && writeFile("device.key", key);
  sendAT("AT+CFSTERM");
  if (!saved) { Serial.println("Couldn't save the certificate on the modem"); return false; }
  Serial.println("Convert: " + sendAT("AT+CSSLCFG=\"convert\",1,\"device.crt\",\"device.key\""));

  // 2. TLS settings. The modem keeps several TLS profiles ("contexts"), and which one MQTT reads
  //    depends on the firmware, so set all three: TLS 1.2 (AWS refuses older), skip the clock check, and SNI.
  for (int ctx = 0; ctx <= 2; ctx++) {
    String c = String(ctx);
    sendAT("AT+CSSLCFG=\"sslversion\"," + c + ",3");
    sendAT("AT+CSSLCFG=\"ignorertctime\"," + c + ",1");
    sendAT("AT+CSSLCFG=\"sni\"," + c + ",\"" + String(endpoint) + "\"");
  }
  
  sendAT("AT+SMSSL=1,\"awsroot.pem\",\"device.crt\"");   // MQTT over TLS: trust Amazon's root CA, log in with this board's certificate

  // 3. Where to connect and who we are
  sendAT("AT+SMDISC");   // drop a connection left over from before a re-flash
  sendAT("AT+SMCONF=\"URL\",\"" + String(endpoint) + "\",8883");
  sendAT("AT+SMCONF=\"CLIENTID\",\"" + String(clientId) + "\"");
  sendAT("AT+SMCONF=\"KEEPTIME\",60");
  sendAT("AT+SMCONF=\"CLEANSS\",1");

  // 4. Connect. The TLS handshake happens here, once, instead of on every send
  sendAT("AT+CMEE=2");                                  // spell out errors instead of a bare ERROR
  Serial.println("Firmware: " + sendAT("AT+CGMR"));     // modem firmware version, for troubleshooting
  String r = sendAT("AT+SMCONN", 30000);
  Serial.println("SMCONN: " + r);
  return r.indexOf("OK") >= 0;
}

bool mqttPublish(const char* topic, const String& message) {
  // QoS 1: AWS acknowledges each message
  modem.print("AT+SMPUB=\"" + String(topic) + "\"," + message.length() + ",1,0\r\n");
  if (waitFor(">", 5000).indexOf(">") < 0) { Serial.println("SMPUB: no prompt"); return false; }   // the modem asks for the message
  modem.print(message);
  String r = waitFor("OK", 10000);
  if (r.indexOf("OK") < 0) { Serial.println("SMPUB failed: " + r); return false; }
  return true;
}

bool mqttReconnect() {
  // The certificate, TLS settings and address from mqttConnect() are still on the modem
  sendAT("AT+SMDISC");
  String r = sendAT("AT+SMCONN", 30000);
  if (r.indexOf("OK") < 0) Serial.println("SMCONN: " + r);
  return r.indexOf("OK") >= 0;
}