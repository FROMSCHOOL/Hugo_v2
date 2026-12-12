/*
 * Hugo Base Drive & Dual Ultrasonic Controller (Arduino + L298N)
 *
 * Hardware:
 *  - L298N Motor Driver (Left + Right Base Wheels)
 *  - 2x HC-SR04 Ultrasonic Sensors (Left + Right front)
 *
 * Receives commands over Serial (115200 baud) from ESP32 / Laptop:
 *   DRV:FORWARD:160
 *   DRV:BACKWARD:160
 *   DRV:LEFT:150
 *   DRV:RIGHT:150
 *   DRV:STOP:0
 *
 * Periodically prints:
 *   US:L:<left_cm>,R:<right_cm>
 */

// L298N Drive Pins
const int PIN_ENA = 5;
const int PIN_IN1 = 6;
const int PIN_IN2 = 7;

const int PIN_ENB = 10;
const int PIN_IN3 = 8;
const int PIN_IN4 = 9;

// 2x HC-SR04 Ultrasonic Pins
const int PIN_US_L_TRIG = 2;
const int PIN_US_L_ECHO = 3;
const int PIN_US_R_TRIG = 4;
const int PIN_US_R_ECHO = 11;

String rxLine = "";
String activeCmd = "STOP";
int activeSpeed = 0;
unsigned long lastCmdMs = 0;
unsigned long lastUsMs = 0;

float readUltrasonicCm(int trigPin, int echoPin) {
  digitalWrite(trigPin, LOW);
  delayMicroseconds(2);
  digitalWrite(trigPin, HIGH);
  delayMicroseconds(10);
  digitalWrite(trigPin, LOW);
  long dur = pulseIn(echoPin, HIGH, 20000UL);
  if (dur == 0) return 200.0;
  return (dur * 0.0343f) * 0.5f;
}

void setDrive(const String& cmd, int spd) {
  spd = constrain(spd, 0, 255);
  activeCmd = cmd;
  activeSpeed = spd;
  lastCmdMs = millis();

  if (cmd == "FORWARD") {
    digitalWrite(PIN_IN1, HIGH); digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, HIGH); digitalWrite(PIN_IN4, LOW);
    analogWrite(PIN_ENA, spd);   analogWrite(PIN_ENB, spd);
  } else if (cmd == "BACKWARD") {
    digitalWrite(PIN_IN1, LOW);  digitalWrite(PIN_IN2, HIGH);
    digitalWrite(PIN_IN3, LOW);  digitalWrite(PIN_IN4, HIGH);
    analogWrite(PIN_ENA, spd);   analogWrite(PIN_ENB, spd);
  } else if (cmd == "LEFT") {
    digitalWrite(PIN_IN1, LOW);  digitalWrite(PIN_IN2, HIGH);
    digitalWrite(PIN_IN3, HIGH); digitalWrite(PIN_IN4, LOW);
    analogWrite(PIN_ENA, spd);   analogWrite(PIN_ENB, spd);
  } else if (cmd == "RIGHT") {
    digitalWrite(PIN_IN1, HIGH); digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, LOW);  digitalWrite(PIN_IN4, HIGH);
    analogWrite(PIN_ENA, spd);   analogWrite(PIN_ENB, spd);
  } else {
    digitalWrite(PIN_IN1, LOW);  digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, LOW);  digitalWrite(PIN_IN4, LOW);
    analogWrite(PIN_ENA, 0);     analogWrite(PIN_ENB, 0);
  }
}

void handleDriveLine(String line) {
  line.trim();
  if (!line.startsWith("DRV:")) return;
  int c1 = line.indexOf(':', 4);
  if (c1 < 0) {
    setDrive(line.substring(4), 160);
    return;
  }
  String cmd = line.substring(4, c1);
  cmd.toUpperCase();
  int spd = line.substring(c1 + 1).toInt();
  setDrive(cmd, spd);
  Serial.println("ACK:DRV:" + cmd + ":" + String(spd));
}

void setup() {
  Serial.begin(115200);
  int outs[] = {PIN_ENA, PIN_IN1, PIN_IN2, PIN_ENB, PIN_IN3, PIN_IN4, PIN_US_L_TRIG, PIN_US_R_TRIG};
  for (int p : outs) pinMode(p, OUTPUT);
  pinMode(PIN_US_L_ECHO, INPUT);
  pinMode(PIN_US_R_ECHO, INPUT);
  setDrive("STOP", 0);
  Serial.println("READY:HUGO_DRIVE");
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (rxLine.length() > 0) {
        handleDriveLine(rxLine);
        rxLine = "";
      }
    } else if (rxLine.length() < 96) {
      rxLine += c;
    }
  }

  unsigned long now = millis();
  if (now - lastUsMs >= 200) {
    lastUsMs = now;
    float leftCm = readUltrasonicCm(PIN_US_L_TRIG, PIN_US_L_ECHO);
    float rightCm = readUltrasonicCm(PIN_US_R_TRIG, PIN_US_R_ECHO);
    // Hardware emergency stop if moving forward too close (< 18 cm)
    if (activeCmd == "FORWARD" && min(leftCm, rightCm) < 18.0f) {
      setDrive("STOP", 0);
    }
    Serial.print("US:L:");
    Serial.print(leftCm, 1);
    Serial.print(",R:");
    Serial.println(rightCm, 1);
  }
}
