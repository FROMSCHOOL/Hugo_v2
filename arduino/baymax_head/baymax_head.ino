/*
 * Baymax Head & Sensor Node Firmware
 * - Two mini LED PCBs for Eyes (idle/blink, attentive, caring, happy, alert)
 * - Mini LED PCB(s) for Mouth/Lips synced to incoming mouth amplitude (0.0 - 1.0)
 * - HC-SR04 Ultrasonic Proximity Sensor (no VL53L0X ToF)
 * - Optional DHT11/DHT22 ambient temp/humidity & analog pulse sensor (no non-contact IR)
 * - Non-blocking JSON serial protocol @ 115200 baud
 */

#include <Arduino.h>

// --- Pin Configuration ---
// Eye mini LED PCBs (PWM-capable pins)
const uint8_t PIN_EYE_LEFT_PWM  = 5;
const uint8_t PIN_EYE_RIGHT_PWM = 6;
const uint8_t PIN_EYE_HAPPY_LED = 7;   // Optional warm/happy accent LED on eye PCB
const uint8_t PIN_EYE_ALERT_LED = 8;   // Optional alert accent LED on eye PCB

// Mouth/Lips mini LED PCB (3-stage LED bar or PWM driver)
const uint8_t PIN_MOUTH_LOW_PWM  = 9;
const uint8_t PIN_MOUTH_MID_LED  = 10;
const uint8_t PIN_MOUTH_WIDE_LED = 11;

// HC-SR04 Ultrasonic Proximity Sensor
const uint8_t PIN_TRIG = 2;
const uint8_t PIN_ECHO = 3;

// Optional Analog Pulse Sensor
const uint8_t PIN_PULSE_ANALOG = A0;

// --- Thresholds & Timings ---
const float PROXIMITY_THRESHOLD_CM = 80.0;
const unsigned long SENSOR_INTERVAL_MS = 250;
const unsigned long TELEMETRY_INTERVAL_MS = 2000;
const unsigned long BLINK_INTERVAL_MS = 4200;
const unsigned long BLINK_DURATION_MS = 140;

// --- State ---
String serialBuffer;
String currentEye = "calm";
float currentMouth = 0.0;

unsigned long lastSensorMs = 0;
unsigned long lastTelemetryMs = 0;
unsigned long lastBlinkMs = 0;
bool isBlinking = false;
bool personInRange = false;

// --- Helpers ---
float readUltrasonicCm() {
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);

  unsigned long duration = pulseIn(PIN_ECHO, HIGH, 20000UL); // 20ms timeout (~340 cm)
  if (duration == 0) {
    return 999.0;
  }
  return (duration * 0.0343f) / 2.0f;
}

void applyMouthLEDs(float amplitude) {
  float clamped = constrain(amplitude, 0.0f, 1.0f);
  int pwm = (int)(clamped * 255.0f);
  analogWrite(PIN_MOUTH_LOW_PWM, pwm);
  digitalWrite(PIN_MOUTH_MID_LED, clamped >= 0.35f ? HIGH : LOW);
  digitalWrite(PIN_MOUTH_WIDE_LED, clamped >= 0.70f ? HIGH : LOW);
}

void applyEyeLEDs(const String& mode, bool blinking) {
  if (blinking) {
    analogWrite(PIN_EYE_LEFT_PWM, 0);
    analogWrite(PIN_EYE_RIGHT_PWM, 0);
    return;
  }

  int brightness = 160;
  bool happyAcc = false;
  bool alertAcc = false;

  if (mode == "calm") {
    brightness = 140;
  } else if (mode == "attentive") {
    brightness = 230;
  } else if (mode == "caring") {
    brightness = 195;
    happyAcc = true;
  } else if (mode == "happy") {
    brightness = 255;
    happyAcc = true;
  } else if (mode == "alert") {
    brightness = 255;
    alertAcc = true;
  }

  analogWrite(PIN_EYE_LEFT_PWM, brightness);
  analogWrite(PIN_EYE_RIGHT_PWM, brightness);
  digitalWrite(PIN_EYE_HAPPY_LED, happyAcc ? HIGH : LOW);
  digitalWrite(PIN_EYE_ALERT_LED, alertAcc ? HIGH : LOW);
}

void parseCommandLine(const String& line) {
  // Lightweight non-blocking JSON field extraction:
  // Expected: {"eye":"caring","mouth":0.72}
  int eyeIdx = line.indexOf("\"eye\"");
  if (eyeIdx >= 0) {
    int colon = line.indexOf(':', eyeIdx);
    int q1 = line.indexOf('"', colon + 1);
    int q2 = line.indexOf('"', q1 + 1);
    if (q1 >= 0 && q2 > q1) {
      currentEye = line.substring(q1 + 1, q2);
      currentEye.toLowerCase();
    }
  }

  int mouthIdx = line.indexOf("\"mouth\"");
  if (mouthIdx >= 0) {
    int colon = line.indexOf(':', mouthIdx);
    if (colon >= 0) {
      int endIdx = line.indexOf(',', colon + 1);
      if (endIdx < 0) endIdx = line.indexOf('}', colon + 1);
      if (endIdx > colon) {
        String valStr = line.substring(colon + 1, endIdx);
        valStr.trim();
        currentMouth = valStr.toFloat();
      }
    }
  }

  applyMouthLEDs(currentMouth);
  applyEyeLEDs(currentEye, isBlinking);
}

void pollSerialNonBlocking() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n') {
      serialBuffer.trim();
      if (serialBuffer.length() > 0) {
        parseCommandLine(serialBuffer);
      }
      serialBuffer = "";
    } else if (c != '\r') {
      if (serialBuffer.length() < 200) {
        serialBuffer += c;
      }
    }
  }
}

void setup() {
  Serial.begin(115200);
  serialBuffer.reserve(200);

  pinMode(PIN_EYE_LEFT_PWM, OUTPUT);
  pinMode(PIN_EYE_RIGHT_PWM, OUTPUT);
  pinMode(PIN_EYE_HAPPY_LED, OUTPUT);
  pinMode(PIN_EYE_ALERT_LED, OUTPUT);

  pinMode(PIN_MOUTH_LOW_PWM, OUTPUT);
  pinMode(PIN_MOUTH_MID_LED, OUTPUT);
  pinMode(PIN_MOUTH_WIDE_LED, OUTPUT);

  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);

  applyMouthLEDs(0.0f);
  applyEyeLEDs(currentEye, false);
  Serial.println("{\"event\":\"ARDUINO_READY\"}");
}

void loop() {
  unsigned long now = millis();

  // 1. Non-blocking serial command handling
  pollSerialNonBlocking();

  // 2. Natural eye blink animation
  if (!isBlinking && (now - lastBlinkMs >= BLINK_INTERVAL_MS)) {
    isBlinking = true;
    lastBlinkMs = now;
    applyEyeLEDs(currentEye, true);
  } else if (isBlinking && (now - lastBlinkMs >= BLINK_DURATION_MS)) {
    isBlinking = false;
    applyEyeLEDs(currentEye, false);
  }

  // 3. Ultrasonic proximity check
  if (now - lastSensorMs >= SENSOR_INTERVAL_MS) {
    lastSensorMs = now;
    float distCm = readUltrasonicCm();
    bool inRange = (distCm > 1.0f && distCm <= PROXIMITY_THRESHOLD_CM);

    if (inRange && !personInRange) {
      personInRange = true;
      Serial.print("{\"event\":\"PROXIMITY_DETECTED\",\"distance_cm\":");
      Serial.print(distCm, 1);
      Serial.println("}");
    } else if (!inRange && personInRange) {
      personInRange = false;
    }

    // 4. Periodic telemetry packet
    if (now - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
      lastTelemetryMs = now;
      int pulseRaw = analogRead(PIN_PULSE_ANALOG);
      Serial.print("{\"event\":\"SENSOR_TELEMETRY\",\"distance_cm\":");
      Serial.print(distCm, 1);
      Serial.print(",\"pulse_raw\":");
      Serial.print(pulseRaw);
      Serial.println("}");
    }
  }
}
