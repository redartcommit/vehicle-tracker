#include "config.h"
#include "modem.h"

static HardwareSerial& modem = Serial1;   // the serial line wired to the modem

// ---------- Talking to the modem ----------

// Read until `text` or an ERROR shows up, or time runs out. Returns everything read.
static String readUntil(const char* text, uint32_t timeoutMs) {
  String reply;
  uint32_t startedAt = millis();
  while (millis() - startedAt < timeoutMs) {
    if (!modem.available()) { delay(1); continue; }   // rest instead of spinning: it saves battery
    while (modem.available()) reply += (char)modem.read();
    if (reply.indexOf(text) >= 0 || reply.indexOf("ERROR") >= 0) break;
  }
  return reply;
}

static bool waitFor(const char* text, uint32_t timeoutMs) { return readUntil(text, timeoutMs).indexOf(text) >= 0; }
static bool isOk(const String& reply) { return reply.indexOf("OK") >= 0; }

String sendAT(const String& command, uint32_t timeoutMs) {
  while (modem.available()) modem.read();   // clear old bytes
  modem.print(command + "\r\n");
  String reply = readUntil("OK", timeoutMs);
  reply.trim();
  return reply;
}

// ---------- Power and network ----------

// Turn the modem on. If it already answers (still on from before a re-flash),
// skip the power key, because pressing it again would turn it OFF.
void modemPowerOn() {
  modem.begin(115200, SERIAL_8N1, MODEM_RX_PIN, MODEM_TX_PIN);
  if (isOk(sendAT("AT", 1000))) return;   // already on

  pinMode(MODEM_POWER_KEY_PIN, OUTPUT);
  digitalWrite(MODEM_POWER_KEY_PIN, HIGH);   // press the power key...
  delay(1000);
  digitalWrite(MODEM_POWER_KEY_PIN, LOW);    // ...and let go

  for (int i = 0; i < 20; i++) {   // wait up to ~30 s for it to boot
    if (isOk(sendAT("AT", 1000))) return;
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
    String registration = sendAT("AT+CEREG?");
    // ",1" = home network, ",5" = roaming (normal for Hologram)
    joined = registration.indexOf(",1") >= 0 || registration.indexOf(",5") >= 0;
    if (!joined) { Serial.print("."); delay(2000); }
  }
  Serial.println(joined ? " joined" : " failed");
  if (!joined) return false;

  Serial.println("Signal: " + sendAT("AT+CSQ"));     // +CSQ: 15,99 -> first number 0-31, higher is better
  Serial.println("Carrier: " + sendAT("AT+COPS?"));  // which network it joined

  // 4. Open the data connection and show the IP the network gave us
  sendAT("AT+CNACT=1,\"hologram\"", 10000);
  delay(3000);
  String dataConnection = sendAT("AT+CNACT?");
  Serial.println("Data: " + dataConnection);         // +CNACT: 1,"10.x.x.x" = connected
  return dataConnection.indexOf("+CNACT: 1") >= 0;
}

// ---------- Certificates ----------

// Save text as a file on the modem. Only works between AT+CFSINIT and AT+CFSTERM.
static bool saveFile(const char* name, const char* contents) {
  modem.print(String("AT+CFSWFILE=3,\"") + name + "\",0," + String(strlen(contents)) + ",10000\r\n");
  if (!waitFor("DOWNLOAD", 5000)) return false;
  modem.print(contents);
  return waitFor("OK", 10000);
}

static bool saveCertificates(const char* rootCa, const char* certificate, const char* privateKey) {
  sendAT("AT+CFSINIT");
  bool saved = saveFile("awsroot.pem", rootCa) && saveFile("device.crt", certificate) && saveFile("device.key", privateKey);
  sendAT("AT+CFSTERM");
  if (!saved) { Serial.println("Couldn't save the certificates on the modem"); return false; }

  // Convert them into the form the modem's TLS uses: Amazon's root CA, then this board's certificate and key as a pair
  if (!isOk(sendAT("AT+CSSLCFG=\"convert\",2,\"awsroot.pem\""))) { Serial.println("CA load FAILED"); return false; }
  Serial.println("Convert: " + sendAT("AT+CSSLCFG=\"convert\",1,\"device.crt\",\"device.key\""));
  return true;
}

// ---------- MQTT ----------

bool mqttConnect(const char* endpoint, const char* clientId, const char* rootCa, const char* certificate, const char* privateKey) {
  // 1. The certificates stay on the modem, so save them once, and again only if connecting fails
  static bool certificatesSaved = false;
  if (!certificatesSaved && !saveCertificates(rootCa, certificate, privateKey)) return false;

  // 2. TLS settings. The modem keeps several TLS profiles ("contexts"), and which one MQTT reads
  //    depends on the firmware, so set all three: TLS 1.2 (AWS refuses older), skip the clock check, and SNI.
  for (int i = 0; i <= 2; i++) {
    String profile = String(i);
    sendAT("AT+CSSLCFG=\"sslversion\"," + profile + ",3");
    sendAT("AT+CSSLCFG=\"ignorertctime\"," + profile + ",1");
    sendAT("AT+CSSLCFG=\"sni\"," + profile + ",\"" + String(endpoint) + "\"");
  }

  sendAT("AT+SMSSL=1,\"awsroot.pem\",\"device.crt\"");   // MQTT over TLS: trust Amazon's root CA, log in with this board's certificate

  // 3. Where to connect and who we are
  sendAT("AT+SMDISC");   // drop a connection left over from before a re-flash
  sendAT("AT+SMCONF=\"URL\",\"" + String(endpoint) + "\",8883");
  sendAT("AT+SMCONF=\"CLIENTID\",\"" + String(clientId) + "\"");
  sendAT("AT+SMCONF=\"KEEPTIME\",30");
  sendAT("AT+SMCONF=\"CLEANSS\",1");

  // 4. Connect. The TLS handshake happens here, once, instead of on every send
  sendAT("AT+CMEE=2");                                  // spell out errors instead of a bare ERROR
  Serial.println("Firmware: " + sendAT("AT+CGMR"));     // modem firmware version, for troubleshooting
  String reply = sendAT("AT+SMCONN", 30000);
  Serial.println("SMCONN: " + reply);
  certificatesSaved = isOk(reply);
  return isOk(reply);
}

bool mqttPublish(const char* topic, const String& message) {
  // QoS 1: AWS acknowledges each message
  modem.print("AT+SMPUB=\"" + String(topic) + "\"," + message.length() + ",1,0\r\n");
  if (!waitFor(">", 5000)) { Serial.println("SMPUB: no prompt"); return false; }   // the modem asks for the message
  modem.print(message);
  String reply = readUntil("OK", 10000);
  if (!isOk(reply)) Serial.println("SMPUB failed: " + reply);
  return isOk(reply);
}

bool mqttReconnect() {
  // The certificate, TLS settings and address from mqttConnect() are still on the modem
  sendAT("AT+SMDISC");
  String reply = sendAT("AT+SMCONN", 30000);
  if (!isOk(reply)) Serial.println("SMCONN: " + reply);
  return isOk(reply);
}
