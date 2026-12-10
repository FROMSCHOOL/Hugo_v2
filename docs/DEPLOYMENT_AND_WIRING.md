# Baymax Companion System — Deployment & Wiring Guide

## 1. Arduino Pinout (Mini LED PCBs + HC-SR04 + Optional Pulse)

| Signal | Arduino Pin | Notes |
| --- | --- | --- |
| Left Eye Mini LED PCB | `D5` (PWM) | Brightness & blink animation |
| Right Eye Mini LED PCB | `D6` (PWM) | Brightness & blink animation |
| Eye Happy / Caring Accent | `D7` | High during `caring` / `happy` |
| Eye Alert Accent | `D8` | High during `alert` |
| Mouth Mini LED PCB (Low/PWM) | `D9` (PWM) | Driven by `mouth` amplitude (`0.0–1.0`) |
| Mouth Mini LED PCB (Mid) | `D10` | Active when `mouth >= 0.35` |
| Mouth Mini LED PCB (Wide) | `D11` | Active when `mouth >= 0.70` |
| HC-SR04 `TRIG` | `D2` | Ultrasonic proximity (< 80 cm) |
| HC-SR04 `ECHO` | `D3` | Ultrasonic echo return |
| Optional Pulse Sensor | `A0` | Analog heart-rate/pulse input |

> **Design Note:** No VL53L0X ToF sensor, no non-contact IR temperature sensor, no Raspberry Pi, no dedicated belly HDMI monitor, and no physical hug hardware are used.

## 2. Target Laptop Setup
```bash
git clone <your-repo-url>
cd Hugo_v2
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:
- `HACKCLUB_AI_BASE_URL=https://ai.hackclub.com/proxy/v1`
- `HACKCLUB_AI_API_KEY=<your-key>`
- `BAYMAX_SERIAL_PORT=/dev/ttyUSB0` (or `COM3` on Windows; set `BAYMAX_MOCK_SERIAL=true` to test without Arduino)
- `BAYMAX_TTS_BACKEND=chatterbox_turbo` (or `mock` for dry-run testing without GPU weights)

Run the server:
```bash
uvicorn baymax.server.app:app --host 0.0.0.0 --port 8000
```

## 3. Stomach Tablet Connection
1. Connect the stomach tablet to the same local Wi-Fi network as the laptop.
2. Open `http://<laptop-ip>:8000` in the tablet browser.
3. Tap **Enable Cam & Mic** so the tablet streams camera frames and microphone audio to the laptop.
4. To end any active care session, say or tap **"I am satisfied with my care"**.
