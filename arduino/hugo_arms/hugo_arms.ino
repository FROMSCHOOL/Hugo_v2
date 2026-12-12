/*
 * Hugo Dual-Arm Controller (Separate Arduino Mega / Uno)
 * Receives UART serial commands from ESP32 (115200 baud).
 *
 * BOTH ARMS (Left + Right — doubled mechanism):
 *  - 2x Shoulder Big Gear Motors (L + R): slow PWM rotation only
 *  - 2x MG996R Big Elbow Servos (L + R): +-90 deg around 90 deg center (0..180 deg)
 *  - 2x BO Motors (L + R): spin BACKWARDS to pull elbow up; STOP -> elbow goes flat
 *  - 6x Small Claw Servos (3x Left + 3x Right): 3-finger claw grab/open action
 *
 * NOTE: On Arduino Uno, pins 9 & 10 lose analogWrite() when Servo library is active,
 * so PWM pins 3, 5, 6, 11 (or Mega pins 2..13, 44..46) are used cleanly.
 * Target board below uses Arduino Mega 2560 pinout by default (all 8 servos + 4 DC motors
 * without timer conflicts). See assemble.md for Uno + PCA9685 mapping.
 */

#include <Servo.h>

// ---------------- PIN DEFINITIONS (Arduino Mega 2560) ----------------
// Left Arm Servos
const int PIN_L_ELBOW_MG996R = 22;
const int PIN_L_CLAW_1       = 23;
const int PIN_L_CLAW_2       = 24;
const int PIN_L_CLAW_3       = 25;

// Right Arm Servos
const int PIN_R_ELBOW_MG996R = 26;
const int PIN_R_CLAW_1       = 27;
const int PIN_R_CLAW_2       = 28;
const int PIN_R_CLAW_3       = 29;

// Left Shoulder Big Gear Motor (L298N #1 Channel A) - SLOW PWM
const int PIN_L_SHL_EN  = 2;   // PWM
const int PIN_L_SHL_IN1 = 30;
const int PIN_L_SHL_IN2 = 31;

// Right Shoulder Big Gear Motor (L298N #1 Channel B) - SLOW PWM
const int PIN_R_SHL_EN  = 3;   // PWM
const int PIN_R_SHL_IN1 = 32;
const int PIN_R_SHL_IN2 = 33;

// Left BO Motor (L298N #2 Channel A) - Spin BACKWARDS to pull elbow, STOP -> flat
const int PIN_L_BO_EN   = 4;   // PWM
const int PIN_L_BO_IN1  = 34;
const int PIN_L_BO_IN2  = 35;

// Right BO Motor (L298N #2 Channel B) - Spin BACKWARDS to pull elbow, STOP -> flat
const int PIN_R_BO_EN   = 5;   // PWM
const int PIN_R_BO_IN1  = 36;
const int PIN_R_BO_IN2  = 37;

// ---------------- TUNABLE CONSTANTS ----------------
const int SHOULDER_SLOW_PWM   = 75;   // ~29% duty cycle for slow shoulder rotation
const int BO_PULL_PWM         = 190;  // Backward spin power to pull elbow up
const int ELBOW_CENTER_DEG    = 90;   // Neutral
const int CLAW_OPEN_DEG       = 25;
const int CLAW_GRAB_DEG       = 115;
const int CLAW_LOLLIPOP_DEG   = 95;
const unsigned long SHOULDER_PULSE_MS = 900; // Auto-stop shoulder rotation safety pulse

// ---------------- SERVO OBJECTS ----------------
Servo lElbow, lClaw1, lClaw2, lClaw3;
Servo rElbow, rClaw1, rClaw2, rClaw3;

int lElbowTarget = ELBOW_CENTER_DEG;
int rElbowTarget = ELBOW_CENTER_DEG;
int lElbowCurr   = ELBOW_CENTER_DEG;
int rElbowCurr   = ELBOW_CENTER_DEG;

unsigned long lShoulderStopAt = 0;
unsigned long rShoulderStopAt = 0;
unsigned long lastServoStepMs = 0;
String rxLine = "";

// ---------------- MOTOR HELPERS ----------------
void setShoulderMotor(bool isLeft, int dir, int pwm) {
  int enPin  = isLeft ? PIN_L_SHL_EN  : PIN_R_SHL_EN;
  int in1Pin = isLeft ? PIN_L_SHL_IN1 : PIN_R_SHL_IN1;
  int in2Pin = isLeft ? PIN_L_SHL_IN2 : PIN_R_SHL_IN2;

  if (dir > 0) {
    digitalWrite(in1Pin, HIGH);
    digitalWrite(in2Pin, LOW);
    analogWrite(enPin, constrain(pwm, 0, 110)); // Hard-capped slow speed
  } else if (dir < 0) {
    digitalWrite(in1Pin, LOW);
    digitalWrite(in2Pin, HIGH);
    analogWrite(enPin, constrain(pwm, 0, 110));
  } else {
    digitalWrite(in1Pin, LOW);
    digitalWrite(in2Pin, LOW);
    analogWrite(enPin, 0);
  }
}

// BO Motor: spins BACKWARDS to pull elbow; when stopped, elbow goes flat.
void setBoMotor(bool isLeft, bool pullUp) {
  int enPin  = isLeft ? PIN_L_BO_EN  : PIN_R_BO_EN;
  int in1Pin = isLeft ? PIN_L_BO_IN1 : PIN_R_BO_IN1;
  int in2Pin = isLeft ? PIN_L_BO_IN2 : PIN_R_BO_IN2;

  if (pullUp) {
    // Reverse polarity ("backwards") to wind cable / pull elbow
    digitalWrite(in1Pin, LOW);
    digitalWrite(in2Pin, HIGH);
    analogWrite(enPin, BO_PULL_PWM);
  } else {
    // Stop spinning -> elbow drops flat
    digitalWrite(in1Pin, LOW);
    digitalWrite(in2Pin, LOW);
    analogWrite(enPin, 0);
  }
}

void setClaw(bool isLeft, int deg) {
  deg = constrain(deg, 10, 140);
  if (isLeft) {
    lClaw1.write(deg);
    lClaw2.write(deg);
    lClaw3.write(deg);
  } else {
    rClaw1.write(deg);
    rClaw2.write(deg);
    rClaw3.write(deg);
  }
}

void setElbowTarget(bool isLeft, int deg) {
  // MG996R +-90 deg around 90 deg center -> 0..180 deg
  deg = constrain(deg, 0, 180);
  if (isLeft) lElbowTarget = deg;
  else rElbowTarget = deg;
}

void stopAllMotors() {
  setShoulderMotor(true, 0, 0);
  setShoulderMotor(false, 0, 0);
  setBoMotor(true, false);
  setBoMotor(false, false);
  lShoulderStopAt = 0;
  rShoulderStopAt = 0;
}

// ---------------- HIGH-LEVEL HUGO POSES ----------------
void applyPose(const String& pose) {
  if (pose == "REST") {
    stopAllMotors();
    setElbowTarget(true, 90);
    setElbowTarget(false, 90);
    setClaw(true, CLAW_OPEN_DEG);
    setClaw(false, CLAW_OPEN_DEG);
  } else if (pose == "WAVE") {
    // Pull right elbow with BO motor + rotate right shoulder slowly + wave elbow +-90
    setShoulderMotor(false, 1, SHOULDER_SLOW_PWM);
    rShoulderStopAt = millis() + SHOULDER_PULSE_MS;
    setBoMotor(false, true);
    setElbowTarget(false, 165);
    setClaw(false, CLAW_OPEN_DEG);
  } else if (pose == "POINT_UI") {
    setBoMotor(true, true);
    setElbowTarget(true, 135);
    setClaw(true, CLAW_OPEN_DEG);
  } else if (pose == "OFFER_LOLLIPOP") {
    // Right arm lifts & gently closes 3-servo claw around lollipop
    setShoulderMotor(false, 1, SHOULDER_SLOW_PWM);
    rShoulderStopAt = millis() + 700;
    setBoMotor(false, true);
    setElbowTarget(false, 140);
    setClaw(false, CLAW_LOLLIPOP_DEG);
  } else if (pose == "COMFORT_REACH") {
    // Both arms gently lift and open claws
    setShoulderMotor(true, 1, SHOULDER_SLOW_PWM);
    setShoulderMotor(false, 1, SHOULDER_SLOW_PWM);
    lShoulderStopAt = millis() + 700;
    rShoulderStopAt = millis() + 700;
    setBoMotor(true, true);
    setBoMotor(false, true);
    setElbowTarget(true, 130);
    setElbowTarget(false, 130);
    setClaw(true, CLAW_OPEN_DEG);
    setClaw(false, CLAW_OPEN_DEG);
  }
}

void handleCommand(String cmd) {
  cmd.trim();
  if (cmd.length() == 0) return;

  if (cmd.startsWith("ARM:")) {
    String pose = cmd.substring(4);
    pose.toUpperCase();
    applyPose(pose);
    Serial.println("ACK:ARM:" + pose);
  } else if (cmd == "STOP_ALL") {
    stopAllMotors();
    Serial.println("ACK:STOP_ALL");
  } else if (cmd.startsWith("SHL:")) {
    // Format: SHL:L:FWD | SHL:L:REV | SHL:L:STOP | SHL:R:...
    bool isLeft = (cmd.charAt(4) == 'L');
    String act = cmd.substring(6);
    if (act == "FWD") {
      setShoulderMotor(isLeft, 1, SHOULDER_SLOW_PWM);
      if (isLeft) lShoulderStopAt = millis() + SHOULDER_PULSE_MS;
      else rShoulderStopAt = millis() + SHOULDER_PULSE_MS;
    } else if (act == "REV") {
      setShoulderMotor(isLeft, -1, SHOULDER_SLOW_PWM);
      if (isLeft) lShoulderStopAt = millis() + SHOULDER_PULSE_MS;
      else rShoulderStopAt = millis() + SHOULDER_PULSE_MS;
    } else {
      setShoulderMotor(isLeft, 0, 0);
    }
    Serial.println("ACK:" + cmd);
  } else if (cmd.startsWith("ELB:")) {
    // Format: ELB:L:0..180 or ELB:R:0..180
    bool isLeft = (cmd.charAt(4) == 'L');
    int deg = cmd.substring(6).toInt();
    setElbowTarget(isLeft, deg);
    Serial.println("ACK:" + cmd);
  } else if (cmd.startsWith("BO:")) {
    // Format: BO:L:PULL | BO:L:FLAT | BO:R:PULL | BO:R:FLAT
    bool isLeft = (cmd.charAt(3) == 'L');
    bool pull = cmd.endsWith("PULL");
    setBoMotor(isLeft, pull);
    Serial.println("ACK:" + cmd);
  } else if (cmd.startsWith("CLAW:")) {
    // Format: CLAW:L:GRAB | CLAW:L:OPEN | CLAW:R:GRAB | CLAW:R:OPEN
    bool isLeft = (cmd.charAt(5) == 'L');
    int deg = cmd.endsWith("GRAB") ? CLAW_GRAB_DEG : CLAW_OPEN_DEG;
    setClaw(isLeft, deg);
    Serial.println("ACK:" + cmd);
  } else {
    Serial.println("ERR:UNKNOWN:" + cmd);
  }
}

void setup() {
  Serial.begin(115200);

  int outPins[] = {
    PIN_L_SHL_EN, PIN_L_SHL_IN1, PIN_L_SHL_IN2,
    PIN_R_SHL_EN, PIN_R_SHL_IN1, PIN_R_SHL_IN2,
    PIN_L_BO_EN,  PIN_L_BO_IN1,  PIN_L_BO_IN2,
    PIN_R_BO_EN,  PIN_R_BO_IN1,  PIN_R_BO_IN2
  };
  for (int p : outPins) pinMode(p, OUTPUT);

  lElbow.attach(PIN_L_ELBOW_MG996R);
  lClaw1.attach(PIN_L_CLAW_1);
  lClaw2.attach(PIN_L_CLAW_2);
  lClaw3.attach(PIN_L_CLAW_3);

  rElbow.attach(PIN_R_ELBOW_MG996R);
  rClaw1.attach(PIN_R_CLAW_1);
  rClaw2.attach(PIN_R_CLAW_2);
  rClaw3.attach(PIN_R_CLAW_3);

  applyPose("REST");
  Serial.println("READY:HUGO_ARMS");
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (rxLine.length() > 0) {
        handleCommand(rxLine);
        rxLine = "";
      }
    } else if (rxLine.length() < 96) {
      rxLine += c;
    }
  }

  unsigned long now = millis();

  // Safety auto-stop for slow shoulder rotation pulses
  if (lShoulderStopAt > 0 && now >= lShoulderStopAt) {
    setShoulderMotor(true, 0, 0);
    lShoulderStopAt = 0;
  }
  if (rShoulderStopAt > 0 && now >= rShoulderStopAt) {
    setShoulderMotor(false, 0, 0);
    rShoulderStopAt = 0;
  }

  // Smoothly ramp MG996R elbow servos every 20 ms to prevent brownouts
  if (now - lastServoStepMs >= 20) {
    lastServoStepMs = now;
    if (lElbowCurr < lElbowTarget) lElbowCurr += min(3, lElbowTarget - lElbowCurr);
    else if (lElbowCurr > lElbowTarget) lElbowCurr -= min(3, lElbowCurr - lElbowTarget);
    lElbow.write(lElbowCurr);

    if (rElbowCurr < rElbowTarget) rElbowCurr += min(3, rElbowTarget - rElbowCurr);
    else if (rElbowCurr > rElbowTarget) rElbowCurr -= min(3, rElbowCurr - rElbowTarget);
    rElbow.write(rElbowCurr);
  }
}
