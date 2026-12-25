#pragma once
#include <Arduino.h>

// ---------- Timing ----------
const uint32_t LOOP_PAUSE_MS = 250;                      // reading the car and sending take most of a second on their own
const uint32_t SLOW_READ_INTERVAL_MS = 30000;            // fuel, battery, odometer and fault codes change slowly
const uint32_t ACTIVE_READING_INTERVAL_MS = 1000;        // engine running or car moving
const uint32_t PARKED_READING_INTERVAL_MS = 60000;       // parked, or the car isn't answering
const uint32_t RECONNECT_INTERVAL_MS = 30000;            // to AWS, after a drop
const uint32_t ADAPTER_RETRY_INTERVAL_MS = 20000;

// ---------- What counts as moving ----------
const float MOVING_SPEED_MPH = 2.0;
const float GPS_MOVING_SPEED_MPH = 5.0;                  // GPS speed wobbles when standing still, so it takes more to count
const int PASSES_TO_CONFIRM_STOP = 2;                    // the car can miss one question, which isn't the same as stopping

// ---------- Pins on the LilyGO T-SIM7000G ----------
const int MODEM_TX_PIN = 27;                             // ESP32 -> modem
const int MODEM_RX_PIN = 26;                             // modem -> ESP32
const int MODEM_POWER_KEY_PIN = 4;
const int BATTERY_PIN = 35;                              // the board's own battery, at half its real voltage

// ---------- The OBD adapter ----------
const bool USE_BLUETOOTH_ADAPTER = true;                 // true = the real adapter, in the car. false = the emulator, at the desk
const char* const ADAPTER_BLUETOOTH_NAME = "OBDII";      // as shown in nRF Connect
const char* const EMULATOR_HOST = "192.168.4.26";        // the laptop's address on the local network
const uint16_t EMULATOR_PORT = 35001;                    // the emulator only listens on localhost:35000, so socat forwards this port to it
