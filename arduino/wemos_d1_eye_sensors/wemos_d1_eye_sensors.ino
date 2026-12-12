/*
 * Hugo Lolin Wemos D1 R2 / Mini — 12V Eye Light Relay + Chest Sensor Node
 *
 * Use this if you run the 12V Eye Relay + Chest Sensors directly on the
 * Lolin Wemos D1 R2 / Mini over Wi-Fi while ESP32 handles the Arm Arduino UART bridge.
 *
 * NOTE: ESP8266 (Wemos D1) has ONE analog input (A0, 0-3.3V on Wemos).
 *  - Connect MQ-135 (or ECG/EMG via CD4051/ADS1115 mux) to A0.
 *  - 12V Eye Light Relay module IN -> D1 (GPIO5).
 */

#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <WiFiClient.h>

const char* WIFI_SSID   = "YOUR_WIFI_SSID";
const char* WIFI_PASS   = "YOUR_WIFI_PASSWORD";
const char* SERVER_BASE = "http://192.168.1.100:8000";

const int PIN_EYE_RELAY = D1; // GPIO5 -> 12V Eye Light Relay IN
const int PIN_ANALOG    = A0; // Chest analog sensor (MQ-135 / ECG / EMG)

unsigned long lastPollMs = 0;
unsigned long lastPostMs = 0;

void setup() {
  Serial.begin(115200);
  pinMode(PIN_EYE_RELAY, OUTPUT);
  digitalWrite(PIN_EYE_RELAY, LOW);

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Connecting Wemos D1 to Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(400);
    Serial.print(".");
  }
  Serial.println("\nConnected: " + WiFi.localIP().toString());
}

void loop() {
  unsigned long now = millis();

  if (WiFi.status() == WL_CONNECTED && now - lastPollMs >= 500) {
    lastPollMs = now;
    WiFiClient client;
    HTTPClient http;
    http.begin(client, String(SERVER_BASE) + "/api/status");
    int code = http.GET();
    if (code == 200) {
      String body = http.getString();
      // Turn 12V eye light ON whenever Hugo is not IDLE
      bool isIdle = body.indexOf("\"ui_status\":\"IDLE\"") >= 0;
      digitalWrite(PIN_EYE_RELAY, isIdle ? LOW : HIGH);
    }
    http.end();
  }

  if (WiFi.status() == WL_CONNECTED && now - lastPostMs >= 2000) {
    lastPostMs = now;
    int a0 = analogRead(PIN_ANALOG);
    WiFiClient client;
    HTTPClient http;
    http.begin(client, String(SERVER_BASE) + "/api/event");
    http.addHeader("Content-Type", "application/json");
    String json = "{\"event_type\":\"SENSOR_TICK\",\"source\":\"wemos_d1_chest\",\"payload\":{\"mq135_raw\":" + String(a0) + "}}";
    http.POST(json);
    http.end();
  }
}
