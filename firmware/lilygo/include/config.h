#pragma once
#include <Arduino.h>

// ---------- Settings ----------

// ELM327: this is the emulator on the laptop
const char* const ELM_HOST = "192.168.4.26";  // your laptop local network IP
const uint16_t ELM_PORT = 35001;              // socat relay: emulator only listens on localhost:35000, so socat forwards 35001 to it

// How often to read from ELM327
const uint32_t FAST_MS = 250;     // pause between passes. Reading the car and sending take most of a second on their own
const uint32_t SLOW_MS = 30000;   // slow readings + fault codes: every 30 seconds

// How often to send a reading to AWS IoT Core
const uint32_t SEND_ACTIVE_MS  = 1000;    // engine running or car moving: about one reading a second
const uint32_t SEND_PARKED_MS  = 60000;   // parked, or the car isn't answering
const float    DRIVING_MPH     = 2.0;     // above this counts as driving
const uint32_t RETRY_MS        = 30000;   // after a drop, try to reconnect this often

// Modem pins on the LilyGO T-SIM7000G
const int MODEM_TX  = 27;   // ESP32 -> modem
const int MODEM_RX  = 26;   // modem -> ESP32
const int MODEM_PWR = 4;    // the modem's power key

// Where the ELM327 is: false = emulator over WiFi (desk), true = real adapter over BLE (car)
const bool ELM_USE_BLE = true;
const char* const ELM_BLE_NAME = "OBDII";   // the adapter's name from nRF Connect