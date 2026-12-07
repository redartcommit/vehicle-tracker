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

int modemPost(const String& host, const char* path, const String& body, const char* deviceKey) {
  // TLS settings
  sendAT("AT+CSSLCFG=\"sslversion\",1,3");                    // TLS 1.2
  sendAT("AT+CSSLCFG=\"ignorertctime\",1,1");                  // modem clock isn't set; the cert chain is still checked
  sendAT("AT+CSSLCFG=\"sni\",1,\"" + host + "\"");             // AWS needs the hostname during the handshake
  sendAT("AT+SHSSL=1,\"awsroot.pem\"");                        // only trust servers signed by Amazon's root CA

  // Connect to the API
  
  sendAT("AT+SHCONF=\"URL\",\"https://" + host + "\"");

  sendAT("AT+SHDISC");   // close any session left open from an earlier failed try

  sendAT("AT+SHCONF=\"BODYLEN\",4096");   // largest BODYLEN this firmware accepts

  sendAT("AT+SHCONF=\"HEADERLEN\",350");
  String conn = sendAT("AT+SHCONN", 30000);
  if (conn.indexOf("OK") < 0) { Serial.println("SHCONN failed: " + conn); return -1; }

  // Headers
  sendAT("AT+SHCHEAD");
  sendAT("AT+SHAHEAD=\"Content-Type\",\"application/json\"");
  sendAT("AT+SHAHEAD=\"X-Device-Key\",\"" + String(deviceKey) + "\"");

  // This firmware wants the body inside the command, with each " escaped as \"
  String esc = body;
  esc.replace("\"", "\\\"");
  String bod = sendAT("AT+SHBOD=\"" + esc + "\"," + String(body.length()), 5000);
  if (bod.indexOf("\nOK") < 0) {
    Serial.println("SHBOD failed: " + bod);
    sendAT("AT+SHDISC");
    return -3;
  }


  // Send the POST (3 = POST); the answer comes back as  +SHREQ: "POST",202,17
  modem.print("AT+SHREQ=\"" + String(path) + "\",3\r\n");
  String r = waitFor("+SHREQ:", 30000);
  r += waitFor("\n", 500);              // finish the line
  sendAT("AT+SHDISC");

  int i = r.indexOf("+SHREQ:");
  if (i < 0) { Serial.println("No answer: " + r); return -2; }
  int c1 = r.indexOf(',', i);
  int c2 = r.indexOf(',', c1 + 1);
  return r.substring(c1 + 1, c2).toInt();   // the HTTP status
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
  modem.print("AT+SMPUB=\"" + String(topic) + "\"," + message.length() + ",1,0\r\n");
  if (waitFor(">", 5000).indexOf(">") < 0) return false;   // the modem asks for the message
  modem.print(message);
  String r = waitFor("OK", 10000);
  Serial.println("SMPUB: " + r);
  return r.indexOf("OK") >= 0;
}