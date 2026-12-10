/*
 * Baymax Arduino Mega 2560 Firmware
 * Single-board controller for:
 *   - Arm Servos (Shoulder Pin 2, Elbow Pin 3, Wrist Pin 5)
 *   - Hand/Finger Servos (Thumb/Grip Pin 6, Index/Mid Pin 7, Ring/Pinky Pin 8)
 *   - Head Mini LED PCBs: Eyes (Pins 9, 10) & Mouth/Lips (Pins 11, 12)
 *   - HC-SR04 Ultrasonic Sensor (TRIG Pin 22, ECHO Pin 23)
 *   - DHT11/DHT22 Temp & Humidity Sensor (DATA Pin 24)
 *   - Optional I2C Bus (SDA Pin 20, SCL Pin 21) for PCA9685 / OLED
 *
 * POWER RULE:
 *   Power all servos from an external 5V-6V supply and tie its GND to Mega GND.
 *   Never power servos from the Mega's 5V pin.
 *
 * Serial Protocol (115200 baud, newline-terminated):
 *   Laptop -> Mega:
 *     STATE:IDLE | STATE:LISTENING | STATE:THINKING | STATE:SURFING | STATE:SPEAKING | STATE:LOLLIPOP_MODE
 *     MOUTH:0.65
 *     ARM:WAVE | ARM:OFFER_LOLLIPOP | ARM:COMFORT_REACH | ARM:POINT_UI | ARM:REST
 *   Mega -> Laptop:
 *     EVT:PROXIMITY:62
 *     SENS:TEMP:27.4,HUM:64
 *     POSE:OFFER_LOLLIPOP
 */

#include <Arduino.h>
#include <Servo.h>

// --- Pin Map (Arduino Mega 2560) ---
// Arm Servos (PWM)
const uint8_t PIN_SERVO_SHOULDER = 2;
const uint8_t PIN_SERVO_ELBOW    = 3;
const uint8_t PIN_SERVO_WRIST    = 5;

// Hand / Finger Servos (PWM)
const uint8_t PIN_SERVO_GRIP_A   = 6;
const uint8_t PIN_SERVO_GRIP_B   = 7;
const uint8_t PIN_SERVO_GRIP_C   = 8;

// Head Mini LED PCBs (Eyes & Mouth)
const uint8_t PIN_EYE_LEFT_PWM   = 9;
const uint8_t PIN_EYE_RIGHT_PWM  = 10;
const uint8_t PIN_MOUTH_LOW_PWM  = 11;
const uint8_t PIN_MOUTH_HIGH_LED = 12;

// Sensors
const uint8_t PIN_TRIG           = 22;
const uint8_t PIN_ECHO           = 23;
const uint8_t PIN_DHT_DATA       = 24;

// --- Timings & Thresholds ---
const float PROXIMITY_THRESHOLD_CM       = 80.0f;
const unsigned long SENSOR_INTERVAL_MS   = 250UL;
const unsigned long TELEMETRY_INTERVAL_MS = 5000UL;
const unsigned long BLINK_INTERVAL_MS    = 4200UL;
const unsigned long BLINK_DURATION_MS    = 140UL;
const unsigned long SERVO_STEP_MS        = 20UL;  // 50 Hz smooth trajectory updates

// --- Servos & Smooth Trajectory State ---
const uint8_t NUM_SERVOS = 6;
Servo servos[NUM_SERVOS];
const uint8_t SERVO_PINS[NUM_SERVOS] = {
  PIN_SERVO_SHOULDER,
  PIN_SERVO_ELBOW,
  PIN_SERVO_WRIST,
  PIN_SERVO_GRIP_A,
  PIN_SERVO_GRIP_B,
  PIN_SERVO_GRIP_C
};

// Neutral HOME / REST pose (degrees, torso-safe)
float currentAngles[NUM_SERVOS] = { 20.0f, 35.0f, 90.0f, 15.0f, 15.0f, 15.0f };
float targetAngles[NUM_SERVOS]  = { 20.0f, 35.0f, 90.0f, 15.0f, 15.0f, 15.0f };
float stepSpeedDeg = 1.5f;  // Max degrees per 20ms tick (~75 deg/sec gentle motion)

String activePose = "REST";
bool poseReachedReported = true;
bool waveLoopActive = false;
bool wavePhaseUp = true;

// --- LED & Serial State ---
String serialBuffer;
String currentState = "IDLE";
float currentMouth  = 0.0f;

unsigned long lastSensorMs    = 0;
unsigned long lastTelemetryMs = 0;
unsigned long lastBlinkMs     = 0;
unsigned long lastServoStepMs = 0;
bool isBlinking    = false;
bool personInRange = false;

// --- Ultrasonic Helper ---
float readUltrasonicCm() {
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);

  unsigned long duration = pulseIn(PIN_ECHO, HIGH, 20000UL);
  if (duration == 0) {
    return 999.0f;
  }
  return (duration * 0.0343f) / 2.0f;
}

// --- Lightweight Single-Wire DHT11/DHT22 Reader (Pin 24) ---
bool readDhtSensor(float& outTempC, float& outHumPct) {
  uint8_t data[5] = {0, 0, 0, 0, 0};

  pinMode(PIN_DHT_DATA, OUTPUT);
  digitalWrite(PIN_DHT_DATA, LOW);
  delay(18);
  digitalWrite(PIN_DHT_DATA, HIGH);
  delayMicroseconds(40);
  pinMode(PIN_DHT_DATA, INPUT_PULLUP);

  // Wait for DHT response
  if (pulseIn(PIN_DHT_DATA, HIGH, 250) == 0) {
    return false;
  }

  for (int i = 0; i < 40; i++) {
    unsigned long lowUs = pulseIn(PIN_DHT_DATA, LOW, 150);
    unsigned long highUs = pulseIn(PIN_DHT_DATA, HIGH, 150);
    if (lowUs == 0 && highUs == 0) {
      return false;
    }
    data[i / 8] <<= 1;
    if (highUs > 45) {
      data[i / 8] |= 1;
    }
  }

  uint8_t checksum = (uint8_t)(data[0] + data[1] + data[2] + data[3]);
  if (data[4] != checksum) {
    return false;
  }

  // Decode DHT11 (data[1]==0 && data[3]==0) or DHT22
  if (data[1] == 0 && data[3] == 0) {
    outHumPct = (float)data[0];
    outTempC = (float)data[2];
  } else {
    outHumPct = ((data[0] << 8) | data[1]) * 0.1f;
    int rawTemp = ((data[2] & 0x7F) << 8) | data[3];
    outTempC = rawTemp * 0.1f;
    if (data[2] & 0x80) outTempC = -outTempC;
  }
  return true;
}

// --- LED Control ---
void applyMouthLEDs(float amplitude) {
  float clamped = constrain(amplitude, 0.0f, 1.0f);
  analogWrite(PIN_MOUTH_LOW_PWM, (int)(clamped * 255.0f));
  digitalWrite(PIN_MOUTH_HIGH_LED, clamped >= 0.45f ? HIGH : LOW);
}

void applyEyeLEDs(const String& state, bool blinking) {
  if (blinking) {
    analogWrite(PIN_EYE_LEFT_PWM, 0);
    analogWrite(PIN_EYE_RIGHT_PWM, 0);
    return;
  }

  int brightness = 150;
  if (state == "IDLE") {
    brightness = 130;
  } else if (state == "LISTENING" || state == "ONBOARDING") {
    brightness = 225;
  } else if (state == "THINKING" || state == "SURFING") {
    brightness = 195;
  } else if (state == "SPEAKING" || state == "LOLLIPOP_MODE" || state == "LOLLIPOP") {
    brightness = 255;
  } else if (state == "ALERT_CHECK") {
    brightness = 255;
  }

  analogWrite(PIN_EYE_LEFT_PWM, brightness);
  analogWrite(PIN_EYE_RIGHT_PWM, brightness);
}

// --- Smooth Arm & Hand Trajectory Control ---
void setPoseTargets(float sh, float el, float wr, float gA, float gB, float gC, const String& poseName) {
  targetAngles[0] = constrain(sh, 10.0f, 150.0f);
  targetAngles[1] = constrain(el, 15.0f, 145.0f);
  targetAngles[2] = constrain(wr, 20.0f, 160.0f);
  targetAngles[3] = constrain(gA, 0.0f, 120.0f);
  targetAngles[4] = constrain(gB, 0.0f, 120.0f);
  targetAngles[5] = constrain(gC, 0.0f, 120.0f);
  activePose = poseName;
  poseReachedReported = false;
}

void triggerArmGesture(const String& gesture) {
  String g = gesture;
  g.toUpperCase();
  waveLoopActive = false;

  if (g == "WAVE" || g == "GREET_WAVE") {
    waveLoopActive = true;
    wavePhaseUp = true;
    stepSpeedDeg = 2.2f;
    setPoseTargets(115.0f, 110.0f, 70.0f, 95.0f, 95.0f, 95.0f, "WAVE");
  } else if (g == "OFFER_LOLLIPOP") {
    stepSpeedDeg = 1.4f;
    // Gentle forward reach with hand holding/offering lollipop
    setPoseTargets(75.0f, 95.0f, 110.0f, 45.0f, 45.0f, 45.0f, "OFFER_LOLLIPOP");
  } else if (g == "COMFORT_REACH") {
    stepSpeedDeg = 1.2f;
    setPoseTargets(65.0f, 85.0f, 95.0f, 80.0f, 80.0f, 80.0f, "COMFORT_REACH");
  } else if (g == "POINT_UI") {
    stepSpeedDeg = 1.6f;
    setPoseTargets(55.0f, 70.0f, 60.0f, 10.0f, 90.0f, 10.0f, "POINT_UI");
  } else {
    // REST / HOME_IDLE
    stepSpeedDeg = 1.3f;
    setPoseTargets(20.0f, 35.0f, 90.0f, 15.0f, 15.0f, 15.0f, "REST");
  }
}

void updateServoTrajectory() {
  bool allReached = true;
  for (uint8_t i = 0; i < NUM_SERVOS; i++) {
    float diff = targetAngles[i] - currentAngles[i];
    if (fabs(diff) <= stepSpeedDeg) {
      currentAngles[i] = targetAngles[i];
    } else {
      currentAngles[i] += (diff > 0.0f ? stepSpeedDeg : -stepSpeedDeg);
      allReached = false;
    }
    servos[i].write((int)round(currentAngles[i]));
  }

  if (allReached) {
    if (waveLoopActive) {
      wavePhaseUp = !wavePhaseUp;
      targetAngles[2] = wavePhaseUp ? 70.0f : 120.0f;
    } else if (!poseReachedReported) {
      poseReachedReported = true;
      Serial.print("POSE:");
      Serial.println(activePose);
    }
  }
}

// --- Serial Command Parser ---
void handleSerialCommand(const String& rawLine) {
  String line = rawLine;
  line.trim();
  if (line.length() == 0) return;

  if (line.startsWith("STATE:")) {
    currentState = line.substring(6);
    currentState.trim();
    currentState.toUpperCase();
    applyEyeLEDs(currentState, isBlinking);
    return;
  }

  if (line.startsWith("MOUTH:")) {
    currentMouth = line.substring(6).toFloat();
    applyMouthLEDs(currentMouth);
    return;
  }

  if (line.startsWith("ARM:")) {
    String gesture = line.substring(4);
    gesture.trim();
    triggerArmGesture(gesture);
    return;
  }
}

void pollSerialNonBlocking() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n') {
      handleSerialCommand(serialBuffer);
      serialBuffer = "";
    } else if (c != '\r') {
      if (serialBuffer.length() < 160) {
        serialBuffer += c;
      }
    }
  }
}

void setup() {
  Serial.begin(115200);
  serialBuffer.reserve(160);

  for (uint8_t i = 0; i < NUM_SERVOS; i++) {
    servos[i].attach(SERVO_PINS[i]);
    servos[i].write((int)currentAngles[i]);
  }

  pinMode(PIN_EYE_LEFT_PWM, OUTPUT);
  pinMode(PIN_EYE_RIGHT_PWM, OUTPUT);
  pinMode(PIN_MOUTH_LOW_PWM, OUTPUT);
  pinMode(PIN_MOUTH_HIGH_LED, OUTPUT);

  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);

  applyMouthLEDs(0.0f);
  applyEyeLEDs(currentState, false);
  Serial.println("EVT:MEGA_READY");
}

void loop() {
  unsigned long now = millis();

  // 1. Non-blocking serial commands
  pollSerialNonBlocking();

  // 2. Smooth 50Hz servo trajectory interpolation
  if (now - lastServoStepMs >= SERVO_STEP_MS) {
    lastServoStepMs = now;
    updateServoTrajectory();
  }

  // 3. Natural eye blink animation
  if (!isBlinking && (now - lastBlinkMs >= BLINK_INTERVAL_MS)) {
    isBlinking = true;
    lastBlinkMs = now;
    applyEyeLEDs(currentState, true);
  } else if (isBlinking && (now - lastBlinkMs >= BLINK_DURATION_MS)) {
    isBlinking = false;
    applyEyeLEDs(currentState, false);
  }

  // 4. HC-SR04 Ultrasonic proximity detection
  if (now - lastSensorMs >= SENSOR_INTERVAL_MS) {
    lastSensorMs = now;
    float distCm = readUltrasonicCm();
    bool inRange = (distCm > 1.0f && distCm <= PROXIMITY_THRESHOLD_CM);

    if (inRange && !personInRange) {
      personInRange = true;
      Serial.print("EVT:PROXIMITY:");
      Serial.println((int)round(distCm));
    } else if (!inRange && personInRange) {
      personInRange = false;
    }
  }

  // 5. Periodic DHT11/DHT22 environmental telemetry
  if (now - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = now;
    float tempC = 0.0f;
    float humPct = 0.0f;
    if (readDhtSensor(tempC, humPct)) {
      Serial.print("SENS:TEMP:");
      Serial.print(tempC, 1);
      Serial.print(",HUM:");
      Serial.println((int)round(humPct));
    }
  }
}
