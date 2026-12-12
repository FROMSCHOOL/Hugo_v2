# Hugo Hardware Assembly & Wiring Guide (`assemble.md`)

Complete step-by-step build guide, pinout tables, power distribution, and firmware setup for Hugo's **Dual Robotic Arms**, **12V Eye Light**, and **Chest Health Sensors**.

---

## 1. System Architecture

```text
[ Laptop Central Brain (:8000 / :8001) ]
          ▲  Wi-Fi (HTTP GET /api/status, POST /api/event)
          ▼
[ ESP32 Bridge (ESP-IDF: firmware/esp32_hugo_bridge/main/main.c) ]
   ├── GPIO27 ──▶ 12V Eye Light Relay Module ──▶ 12V Eye LED
   ├── ADC1   ──▶ Chest Sensors (ECG AD8232, EMG, MQ-135)
   └── UART2 (GPIO17 TX / GPIO16 RX, 115200 baud, 3.3V↔5V level-shifted)
          │
          ▼
[ Separate Arm Arduino Mega 2560 (arduino/hugo_arms/hugo_arms.ino) ]
   ├── L298N #1 ──▶ Left + Right Shoulder Big Gear Motors (SLOW PWM)
   ├── L298N #2 ──▶ Left + Right BO Motors (Spin BACKWARDS = pull elbow; STOP = flat)
   ├── PWM 22,26 ─▶ Left + Right MG996R Big Elbow Servos (±90° around 90°)
   └── PWM 23-25, 27-29 ─▶ 6x Small Claw Servos (3 Left + 3 Right)
```

> **Optional Wemos D1 R2 / Mini split:** If you keep the 12V Eye Relay + analog chest sensor on a **Lolin Wemos D1 R2 / Mini**, flash `arduino/wemos_d1_eye_sensors/wemos_d1_eye_sensors.ino` to it and let the ESP32 focus on the UART Arm Bridge + remaining ECG/EMG channels.

---

## 2. Bill of Materials (Doubled for Both Arms)

| Subsystem | Component | Qty | Notes |
|---|---|---:|---|
| **Both Arms** | Shoulder Big Gear Motor | **2** | 1 Left + 1 Right — slow PWM rotation only (`SHOULDER_SLOW_PWM = 75`) |
| **Both Arms** | MG996R Big Servo Motor | **2** | 1 Left + 1 Right Elbow (`±90°` around `90°` center) |
| **Both Arms** | BO Motor | **2** | 1 Left + 1 Right — spins **backwards** to pull elbow up; stops -> elbow goes flat |
| **Both Arms** | Small Claw Servo (SG90/MG90S) | **6** | **3 per arm** (3 Left + 3 Right) for 3-finger claw grab |
| **Motor Drivers** | L298N Dual H-Bridge Driver | **2** | #1 drives both Shoulder Gear Motors; #2 drives both BO Motors |
| **Arm MCU** | Arduino Mega 2560 | **1** | Separate arm controller (recommended; avoids Uno timer/pin limits) |
| **Wi-Fi Bridge** | ESP32 DevKit + Lolin Wemos D1 R2/Mini | **1–2** | ESP-IDF `main.c` connects to webserver & UART-bridges to Arm Arduino |
| **Eye Light** | 5V Single-Channel Relay + 12V LED | **1** | Controlled by GPIO27 (ESP32) or D1/GPIO5 (Wemos D1) |
| **Chest Sensors** | ECG (AD8232), EMG Muscle, MQ-135 | **1 each** | Kept near chest *(MLX90614 omitted — out of stock)* |
| **Power** | 12V 5A PSU + 6V 5A Buck (for servos) + 5V USB | **1 set** | **All GNDs MUST be tied together (Common Ground)** |

---

## 3. Exact Pin Connections

### A. Arm Arduino Mega 2560 (`arduino/hugo_arms/hugo_arms.ino`)

#### Left Arm
| Actuator | Arduino Mega Pin | Driver / Rail | Behavior |
|---|---:|---|---|
| Left Shoulder Big Gear Motor | `D2` (ENA), `D30` (IN1), `D31` (IN2) | L298N #1 Ch A (12V) | Slow PWM (`75/255`) |
| Left BO Motor | `D4` (ENA), `D34` (IN1), `D35` (IN2) | L298N #2 Ch A (6–9V) | `IN1=LOW, IN2=HIGH` spins **backwards** to pull elbow; `STOP` -> flat |
| Left Elbow MG996R Servo | `D22` | External 6V 5A PSU | `0°–180°` (`±90°`, smooth ramped) |
| Left Claw Small Servos (x3) | `D23`, `D24`, `D25` | External 5V/6V PSU | `25°` open, `115°` grab, `95°` lollipop |

#### Right Arm
| Actuator | Arduino Mega Pin | Driver / Rail | Behavior |
|---|---:|---|---|
| Right Shoulder Big Gear Motor | `D3` (ENB), `D32` (IN3), `D33` (IN4) | L298N #1 Ch B (12V) | Slow PWM (`75/255`) |
| Right BO Motor | `D5` (ENB), `D36` (IN3), `D37` (IN4) | L298N #2 Ch B (6–9V) | `IN1=LOW, IN2=HIGH` spins **backwards** to pull elbow; `STOP` -> flat |
| Right Elbow MG996R Servo | `D26` | External 6V 5A PSU | `0°–180°` (`±90°`, smooth ramped) |
| Right Claw Small Servos (x3) | `D27`, `D28`, `D29` | External 5V/6V PSU | `25°` open, `115°` grab, `95°` lollipop |

---

### B. ESP32 ↔ Arm Arduino UART Serial Link (CRITICAL: 5V → 3.3V Divider!)

Arduino Mega TX is **5V**, while ESP32 RX (`GPIO16`) is **3.3V only**. Use a resistor divider (`1 kΩ` + `2 kΩ`) on Arduino TX → ESP32 RX:

| ESP32 Pin | Direction | Arm Arduino Mega Pin | Notes |
|---|---|---|---|
| `GPIO17` (UART2 TX) | `──▶` | `RX0 (D0)` | Direct wire (3.3V HIGH is valid for Arduino 5V input) |
| `GPIO16` (UART2 RX) | `◀──` | `TX0 (D1)` via `1 kΩ` series + `2 kΩ` to GND | Drops 5V down to `3.33V` to protect ESP32 |
| `GND` | `──` | `GND` | Mandatory common ground |

> **Tip:** Unplug `RX0/TX0` when flashing the Arduino over USB, then plug them back in after upload.

---

### C. Chest Sensors & 12V Eye Relay

#### On ESP32 (`firmware/esp32_hugo_bridge/main/main.c`)
| Module | Signal Pin | ESP32 Pin | Power |
|---|---|---|---|
| **12V Eye Relay** | `IN` | `GPIO27` | Relay VCC = `5V`, Contact `COM` = `+12V`, `NO` = Eye LED `+`, Eye LED `-` = `GND` |
| **ECG (AD8232)** | `OUTPUT` / `LO+` / `LO-` | `GPIO32` / `GPIO25` / `GPIO26` | **`3.3V`** (Do NOT power AD8232 at 5V!) |
| **EMG Muscle Sensor** | `SIG` | `GPIO33` | `3.3V` or `5V` (keep signal ≤3.3V) |
| **MQ-135 Gas/VOC** | `A0` | `GPIO34` (via 1k/2k divider if 5V AO) | `5V` heater + `GND` (preheat 2–3 min) |

#### If Using Lolin Wemos D1 R2 / Mini (`arduino/wemos_d1_eye_sensors/wemos_d1_eye_sensors.ino`)
| Module | Wemos D1 Pin | Notes |
|---|---|---|
| **12V Eye Relay** | `D1` (`GPIO5`) | Relay switches 12V eye LED |
| **MQ-135 / Chest Analog** | `A0` | Wemos D1 has only **one** analog pin `A0` (max `3.3V` on Wemos) |

---

## 4. Step-by-Step Build & Bring-Up

1. **Power & Ground First (Do NOT connect servos to Arduino 5V!):**
   - Wire the `12V` PSU to L298N #1 (`+12V`) and the Eye Relay `COM`.
   - Wire the `6V 5A` buck converter to all **2× MG996R** and **6× Small Claw Servos** (`+` and `-`).
   - Connect **all GNDs** together (12V PSU `-`, 6V buck `-`, Arduino `GND`, ESP32 `GND`, Wemos `GND`).
2. **Flash & Test the Arm Arduino Alone:**
   - Open `arduino/hugo_arms/hugo_arms.ino` in Arduino IDE (`Arduino Mega 2560`), upload over USB.
   - Open Serial Monitor at `115200` baud and test:
     - `SHL:L:FWD` / `SHL:R:FWD` → verify shoulder gear motors rotate **slowly**.
     - `BO:L:PULL` / `BO:L:FLAT` → verify BO motor spins **backwards** to pull elbow up and drops **flat** when stopped.
     - `ELB:L:0`, `ELB:L:90`, `ELB:L:180` → verify MG996R moves `±90°` smoothly.
     - `CLAW:L:GRAB`, `CLAW:L:OPEN` → verify all 3 small claw servos close/open together.
3. **Wire & Flash ESP32 (`main.c`) / Wemos D1:**
   - Set `WIFI_SSID`, `WIFI_PASS`, and `HUGO_SERVER_BASE` (your laptop's LAN IP, e.g. `http://192.168.1.100:8000`) in `firmware/esp32_hugo_bridge/main/main.c`.
   - Build & flash with ESP-IDF:
     ```bash
     cd firmware/esp32_hugo_bridge
     idf.py set-target esp32
     idf.py build flash monitor
     ```
   - Connect ESP32 `GPIO17/GPIO16` to Arduino `RX0/TX0` (with the `1kΩ/2kΩ` divider).
4. **Verify Live Integration on Laptop Server:**
   - Start Hugo Central Brain (`.\run_server.ps1`).
   - Open Admin Monitor (`http://127.0.0.1:8001`) and check **Sensor Telemetry** for live `ecg_raw`, `emg_raw`, `mq135_raw`, and click **Wave / Offer Lollipop** to watch the Arm Arduino execute poses + the 12V Eye Light turn on!
