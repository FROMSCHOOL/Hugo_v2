# Baymax Companion System — Arduino Mega 2560 Wiring & Deployment Guide

## 1. Single Arduino Mega 2560 Pin Map

| Subsystem | Mega Pin(s) | Notes / Wiring Rule |
| --- | --- | --- |
| USB Serial ↔ Laptop | `Pin 0 (RX0)`, `Pin 1 (TX0)` (via USB) | Keep free for laptop serial commands & sensor/event telemetry. |
| Arm Servos (Shoulder, Elbow, Wrist) | `Pin 2`, `Pin 3`, `Pin 5` (PWM) | Signal wires only; power servos from external 5V–6V supply + shared GND. |
| Hand / Finger Servos (Grip / Lollipop) | `Pin 6`, `Pin 7`, `Pin 8` (PWM) | Uses `Servo.h` with smooth 50 Hz trajectory interpolation. |
| Head LED Eyes & Mouth (Mini LED PCBs) | `Pin 9`, `Pin 10`, `Pin 11`, `Pin 12` (PWM/digital) | `9, 10` = Left/Right Eye LEDs; `11, 12` = Mouth lip-sync LEDs. |
| HC-SR04 Ultrasonic Sensor | `Pin 22 (TRIG)`, `Pin 23 (ECHO)` | Detects person approaching (< 80 cm); power VCC from 5V + shared GND. |
| DHT11 / DHT22 Temp & Humidity | `Pin 24 (DATA)` | Ambient comfort/environment check on scheduled ticks. |
| Optional I2C Bus (PCA9685 / OLED) | `Pin 20 (SDA)`, `Pin 21 (SCL)` | Hardware I2C pins on the Mega (e.g. for a PCA9685 16-ch servo driver). |
| External Power Ground | `GND` (any Mega GND pin) | **Must tie external servo 5V/6V GND to Mega GND** to prevent jitter or resets. |

> **Design Note:** No VL53L0X ToF sensor, no non-contact IR temperature sensor, no Raspberry Pi, no dedicated belly HDMI monitor, and no physical hug hardware are used.

## 2. Serial Command Protocol (115200 baud, line-based)
- **Laptop → Mega**:
  - `STATE:IDLE` | `STATE:LISTENING` | `STATE:THINKING` | `STATE:SURFING` | `STATE:SPEAKING` | `STATE:LOLLIPOP_MODE`
  - `MOUTH:0.65` (mouth openness `0.0` to `1.0` synced with Chatterbox-Turbo audio playback)
  - `ARM:WAVE` | `ARM:OFFER_LOLLIPOP` | `ARM:COMFORT_REACH` | `ARM:POINT_UI` | `ARM:REST`
- **Mega → Laptop**:
  - `EVT:PROXIMITY:62` (distance in cm from HC-SR04)
  - `SENS:TEMP:27.4,HUM:64` (periodic DHT11/DHT22 reading)
  - `POSE:OFFER_LOLLIPOP` (pose completion confirmation)

## 3. Target Laptop Setup
```bash
git clone https://github.com/stairmoss/Hugo_v2.git
cd Hugo_v2
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:
- `HACKCLUB_AI_BASE_URL=https://ai.hackclub.com/proxy/v1`
- `HACKCLUB_AI_API_KEY=<your-key>`
- `BAYMAX_SERIAL_PORT=/dev/ttyUSB0` (or `COM3` on Windows; set `BAYMAX_MOCK_SERIAL=true` to test without Mega)
- `BAYMAX_TTS_BACKEND=chatterbox_turbo` (or `mock` for dry-run testing without GPU weights)

Run the server:
```bash
uvicorn baymax.server.app:app --host 0.0.0.0 --port 8000
```

## 4. Stomach Tablet Connection
1. Connect the stomach tablet to the same local Wi-Fi network as the laptop.
2. Open `http://<laptop-ip>:8000` in the tablet browser.
3. Tap **Enable Cam & Mic** so the tablet streams camera frames and microphone audio to the laptop.
4. To end any active care session, say or tap **"I am satisfied with my care"**.
