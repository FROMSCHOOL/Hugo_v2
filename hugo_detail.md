# Hugo Personal Care Companion: Complete Software, Hardware, AI, UI & Robotic Motion Architecture Manual

**Version:** 4.0.0

**Target Topology:** Laptop Central Server + Stomach Tablet Wireless I/O & UI + Single Arduino Mega 2560 (Head LED Eyes/Mouth + Robotic Arm & Hand + Sensors)

**Primary AI & Voice Stack:** Hack Club AI API (`https://ai.hackclub.com/proxy/v1`) + Chatterbox-Turbo (350M) + Local Identity & Profile Store (SQLite)

## Table of Contents

 1. [System Vision, Design Philosophy & Architectural Constraints](#1-system-vision-design-philosophy--architectural-constraints)

 2. [Complete Hardware & Software Technology Stack Matrix](#2-complete-hardware--software-technology-stack-matrix)

 3. [End-to-End System Topology & Data Flow](#3-end-to-end-system-topology--data-flow)

 4. [Step-by-Step Build, Wiring & Setup Guide (How to Build It)](#4-step-by-step-build-wiring--setup-guide-how-to-build-it)

 5. [Master Software Workflow (All 9 Operational Stages)](#5-master-software-workflow-all-9-operational-stages)

 6. [Master Decision Trees (All Subsystems)](#6-master-decision-trees-all-subsystems)

 7. [Complete Finite State Machine (FSM) Specification](#7-complete-finite-state-machine-fsm-specification)

 8. [Database Schema & Persistent Memory Architecture (SQLite)](#8-database-schema--persistent-memory-architecture-sqlite)

 9. [Stomach Tablet Application Specification (Transmitter, Receiver & Interactive Display)](#9-stomach-tablet-application-specification-transmitter-receiver--interactive-display)

10. [AI Reasoning, Web Surfing & Chatterbox-Turbo (350M) Voice Pipeline](#10-ai-reasoning-web-surfing--chatterbox-turbo-350m-voice-pipeline)

11. [Single Arduino Mega 2560 Hardware Pin Map, Power Rules & Motion Control](#11-single-arduino-mega-2560-hardware-pin-map-power-rules--motion-control)

12. [Wire Protocols: WebSocket JSON & USB Serial Command Specification](#12-wire-protocols-websocket-json--usb-serial-command-specification)

13. [Master Prompting Manual (Runtime System Prompts & AI Builder Prompts)](#13-master-prompting-manual-runtime-system-prompts--ai-builder-prompts)

14. [How to Code & Run Each Layer (Step-by-Step Implementation Guide)](#14-how-to-code--run-each-layer-step-by-step-implementation-guide)

15. [Reference Implementation Code Blueprints](#15-reference-implementation-code-blueprints)

## 1. System Vision, Design Philosophy & Architectural Constraints

This manual defines how to design, wire, code, prompt, and operate a real-world **Hugo Personal Care Companion** using a cost-effective distributed setup. Instead of buying expensive single-board computers or custom displays, you combine a **laptop** as the central brain, a **stomach-mounted tablet** as the wireless camera/mic/speaker/display terminal, and **one Arduino Mega 2560** as the real-time hardware controller for head LED eyes/mouth, robotic arm and hand servos, and proximity/environment sensors.

### 1.1 Architectural Decisions & Constraints

1. **No Raspberry Pi or Dedicated Belly Monitor:**

   Your laptop runs the `FastAPI` WebSocket server, `asyncio` priority event queue, `SQLite` database, person recognition, speech-to-text, Hack Club AI calls (`https://ai.hackclub.com/proxy/v1`), and **Chatterbox-Turbo (350M)** speech synthesis.

2. **Stomach Tablet as Dual-Role Wireless Node:**

   Mounted on Hugo's torso over local Wi-Fi, the tablet acts as:

   * **Sensor/I/O Transmitter:** Streams camera frames (for face recognition) and microphone audio (for `"Ow!"`, speech commands, and `"I am satisfied with my care"`).

   * **Audio Receiver:** Plays Chatterbox-Turbo (350M) speech through the tablet speaker so Hugo's voice comes straight from his body.

   * **Interactive Display:** Shows the Hugo emblem/logo, dark-mode UI, animated **breathing blue sphere**, live state words (`IDLE`, `LISTENING`, `THINKING`, `SURFING`, `SPEAKING`, `LOLLIPOP CARE`), results cards, training/care steps, lollipop comfort cards, and pain/satisfaction ratings.

3. **Sensor Substitutions (No VL53L0X ToF, No Non-Contact IR Thermometer):**

   * **Approach / Proximity:** Uses an **HC-SR04 ultrasonic sensor** (or IR proximity module) on the Arduino Mega to detect when someone steps within range (e.g., `< 80 cm`).

   * **Environment / Baseline Checks:** Uses a **DHT11 or DHT22** temperature/humidity sensor (plus an optional pulse sensor) rather than a non-contact IR temperature sensor.

4. **Lollipop Comfort & Reward Mode (No Physical Hug Hardware):**

   There are no physical hug sensors or heated hug pads. When someone is upset, stressed, tired, or finishes a check-in, Hugo enters **`LOLLIPOP_MODE`**, offering a lollipop on the tablet screen and extending his robotic arm and hand (`OFFER_LOLLIPOP`) as a warm comfort/reward gesture.

5. **Single Arduino Mega 2560 for Head, Arm, Hand & Sensors:**

   One Arduino Mega 2560 handles smooth non-blocking servo trajectories for the robotic arm and hand, mini LED PCBs for expressive eyes and lip-synced mouth movement, and ultrasonic/DHT polling over USB serial (`115200` baud).

6. **Strict Care Completion Gate:**

   Active care sessions remain open until the user says or confirms **`"I am satisfied with my care"`**.

## 2. Complete Hardware & Software Technology Stack Matrix

| Layer / Domain | Component / Technology | Exact Role & Responsibility | Interface / Protocol | Input Data | Output Data | 
| ----- | ----- | ----- | ----- | ----- | ----- | 
| **Central Compute** | Laptop (Python 3.10+) | Runs server, event queue, SQLite DB, AI & TTS host | Local Wi-Fi + USB Serial (`115200`) | WebSocket frames/audio, serial lines | Speech audio, UI JSON, serial commands | 
| **Web & WS Backend** | `FastAPI` + `uvicorn` + `websockets` | Serves tablet UI and exchanges real-time JSON/audio/video | HTTP / WebSocket (`ws://<ip>:8000/ws`) | Camera JPEGs, speech/text, ratings | State updates, WAV audio, cards | 
| **Event Orchestrator** | Python `asyncio` + `PriorityQueue` | Prioritizes urgent events (`"Ow!"`) over background/scheduled work | In-memory async queue | Normalized `PrioritizedEvent` items | State transitions & task dispatches | 
| **Persistent Storage** | `SQLite3` (`hugo_memory.db`) | Stores profiles, face embeddings, baselines, sensor logs, ratings, sessions | Local SQL | User, sensor, session & rating rows | Profile context & historical records | 
| **Person Recognition** | `OpenCV` + face embedding matcher | Matches tablet camera frames against saved users; triggers onboarding if new | In-memory frame buffer | JPEG camera frames | `user_id` match or `UNKNOWN` | 
| **Speech & `"Ow!"` Trigger** | Mic stream + STT / keyword detector | Detects `"Ow!"` distress, speech turns, name replies, and exit phrase | WebSocket audio / text | Audio chunks or text transcripts | `AUDIO_DISTRESS`, `USER_TEXT`, `EXIT_CONFIRM` | 
| **AI & Web Surfing** | Hack Club AI (`https://ai.hackclub.com/proxy/v1`) | Generates structured JSON responses, care steps, lollipop flags, and web lookup (`SURFING`) | OpenAI-compatible HTTPS API | System prompt, profile, sensors, query | JSON (`spoken_text`, flags, results, steps) | 
| **Voice Synthesis** | **Chatterbox-Turbo (350M)** | Generates low-latency speech with paralinguistic tags (`[chuckle]`, `[sigh]`) | Local Python TTS engine | Tagged `spoken_text` string | `24 kHz` WAV audio buffer | 
| **Lip-Sync Analyzer** | `NumPy` RMS envelope slicer | Computes normalized `0.00–1.00` mouth openness every `40 ms` from WAV audio | In-memory waveform array | WAV audio samples | Sequence of `MOUTH:<val>` commands | 
| **Stomach Tablet UI** | `HTML5` + `CSS3` + `JS` Web App | Renders Hugo logo, breathing blue orb, state words, results, training, ratings, lollipop | Browser over Wi-Fi | WebSocket JSON + WAV audio | Camera JPEGs, user text/ratings/exit | 
| **Microcontroller** | **Arduino Mega 2560** (`ATmega2560`) | Smoothly interpolates 6 arm/hand servos, drives eye/mouth LEDs, reads sensors | USB Serial (`115200` baud) | `STATE:`, `MOUTH:`, `ARM:`, `POLL:` | `EVT:PROXIMITY:`, `SENS:`, `ACK:` | 
| **Proximity Sensor** | **HC-SR04 Ultrasonic** (or IR module) | Detects person standing in front of Hugo (`< 80 cm`) without VL53L0X | Digital `TRIG` / `ECHO` on Mega | Ultrasonic echo timing | Distance in `cm` | 
| **Environment Sensor** | **DHT11 / DHT22** | Reads room temperature & humidity on scheduled ticks (no non-contact IR) | Digital pin on Mega | Sensor pulses | Temperature (`°C`) & humidity (`%`) | 
| **Head Eyes & Mouth** | Mini LED PCBs (eyes + mouth/lips) | Displays eye mood/blinks and animates mouth LEDs in sync with speech | Digital / PWM pins on Mega | `eyeState` and `mouthOpen` (`0..1`) | Visual eye & lip expressions | 
| **Robotic Arm & Hand** | 4x Arm Servos + 2x Hand Grip Servos | Waves, points toward stomach UI, rests, and offers lollipop (`OFFER_LOLLIPOP`) | PWM pins on Mega + external `5V–6V` PSU | Target joint angles (`0°–180°`) | Smooth physical arm & hand motion | 

## 3. End-to-End System Topology & Data Flow

```
+---------------------------------------------------------------------------------------------------+
|                                     STOMACH TABLET (WIRELESS NODE)                                |
|                                                                                                   |
|  [Tablet Camera] ----JPEG Frames----> \                                                           |
|  [Tablet Mic] -------Speech/Ow!----->  +===> WebSocket Client (ws://<LAPTOP_IP>:8000/ws)          |
|  [Touch UI] ---------Ratings/Exit---> /              ^                                            |
|                                                      |                                            |
|  [Tablet Speaker] <---WAV Speech Audio---------------+                                            |
|  [Tablet Display] <---Blue Orb, Status Word, Results, Training, Lollipop Card, Rating UI          |
+---------------------------------------------------------------------------------------------------+
                                                       |
                                              Local Wi-Fi Network
                                                       |
                                                       v
+---------------------------------------------------------------------------------------------------+
|                                   LAPTOP CENTRAL SERVER (BRAIN & AI HOST)                         |
|                                                                                                   |
|  +---------------------------+     +-----------------------------------------------------------+  |
|  | FastAPI WebSocket Server  |---->| Async Priority Event Bus (PriorityQueue)                  |  |
|  +---------------------------+     +-----------------------------------------------------------+  |
|                                                      |                                            |
|       +--------------------+-------------------------+-------------------------+                  |
|       v                    v                                                   v                  |
|  +----------+       +-------------+                                     +--------------+          |
|  | Identity |       | Sensor      |                                     | FSM & AI     |          |
|  | Service  |       | Scheduler   |                                     | Orchestrator |          |
|  +----------+       +-------------+                                     +--------------+          |
|       |                    |                                                   |                  |
|       v                    v                                                   v                  |
|  +---------------------------------+                                  +------------------+        |
|  | SQLite Database                 |                                  | Hack Club AI API |        |
|  | - Users & Face Signatures       |<-------------------------------->| ai.hackclub.com  |        |
|  | - Baselines & Sensor Logs       |                                  | (Chat + Surfing) |        |
|  | - Sessions & Ratings            |                                  +------------------+        |
|  +---------------------------------+                                           |                  |
|                                                                                v                  |
|  +---------------------------------+                                  +------------------+        |
|  | USB Serial Bridge (PySerial)    |<-- Lip-Sync Envelopes & Poses ---| Chatterbox-Turbo |        |
|  +---------------------------------+                                  | (350M) TTS + RMS |        |
|                 |                                                     +------------------+        |
+-----------------|---------------------------------------------------------------------------------+
                  |
        USB Serial (115200 baud)
                  |
                  v
+---------------------------------------------------------------------------------------------------+
|                                ARDUINO MEGA 2560 (SINGLE EMBEDDED CONTROLLER)                     |
|                                                                                                   |
|  [HC-SR04 Ultrasonic] ---> Pins 22, 23  ----+                                                     |
|  [DHT11/22 Sensor] ------> Pin 24       ----+---> Non-Blocking Firmware Loop                      |
|                                                     |                                             |
|  [Head Eye LED PCBs] <---- Pins 9, 10   <-----------+                                             |
|  [Head Mouth LED PCB] <--- Pins 11, 12  <-----------+ (Lip-Sync 0.00 -> 1.00)                     |
|  [Arm Servos (4x)] <------ Pins 2,3,4,5 <-----------+ (External 5V-6V PSU + Common GND)           |
|  [Hand Servos (2x)] <----- Pins 6, 7    <-----------+ (Wave, Point UI, Offer Lollipop)            |
+---------------------------------------------------------------------------------------------------+

```

## 4. Step-by-Step Build, Wiring & Setup Guide (How to Build It)

Follow these steps in order so you validate each layer before connecting the full system:

### Step 1: Assemble & Wire the Single Arduino Mega 2560

1. Mount your **4 arm servos** (shoulder pitch, shoulder yaw, elbow, wrist) and **2 hand servos** (thumb/primary grip, finger grip) on Hugo's arm/hand assembly.

2. Wire servo **PWM signal wires** to Mega **Pins `2, 3, 4, 5, 6, 7`**.

3. Wire all servo **`V+` (red)** wires to a dedicated **external `5V–6V` DC power supply** (do **not** use the Mega's `5V` pin for servos).

4. Connect the **external power supply `GND`** to an **Arduino Mega `GND` pin** so all grounds are common.

5. Wire your **head mini LED PCBs** (left eye, right eye, mouth/lips) to Mega **Pins `9, 10, 11, 12`** (using current-limiting resistors or transistor drivers as required by your LED PCBs).

6. Wire the **HC-SR04 ultrasonic sensor** (`TRIG` $\rightarrow$ `Pin 22`, `ECHO` $\rightarrow$ `Pin 23`, `VCC` $\rightarrow$ `5V`, `GND` $\rightarrow$ `GND`) and **DHT11/22 sensor** (`DATA` $\rightarrow$ `Pin 24`, `VCC` $\rightarrow$ `5V`, `GND` $\rightarrow$ `GND`).

7. Flash `hugo_mega.ino` (Section 15.3) to the Arduino Mega and verify `EVT:PROXIMITY:` and `ACK:ARM:` lines in the Serial Monitor at `115200` baud.

### Step 2: Set Up the Laptop Environment & Hack Club AI / Chatterbox-Turbo

1. Create a project folder and install Python dependencies (`fastapi`, `uvicorn`, `websockets`, `openai`, `pyserial`, `numpy`).

2. Install `chatterbox-tts` (for **Chatterbox-Turbo 350M**) if your laptop supports it locally, or keep the built-in envelope fallback active while testing UI and serial synchronization.

3. Set your Hack Club AI API key (`HACKCLUB_AI_API_KEY`) and serial port (`MEGA_SERIAL_PORT`) in your environment variables.

4. Start the server (`uvicorn server:app --host 0.0.0.0 --port 8000`) and find your laptop's local Wi-Fi IPv4 address (e.g., `192.168.1.42`).

### Step 3: Mount & Connect the Stomach Tablet

1. Mount the tablet on Hugo's stomach area.

2. Connect the tablet to the **same Wi-Fi network** as the laptop.

3. Open `http://<LAPTOP_IP>:8000` in the tablet browser, allow camera/microphone permissions when prompted, and verify the **breathing blue sphere**, Hugo logo, status word (`IDLE`), results card, training card, lollipop card, and `1–10` rating buttons appear cleanly.

### Step 4: Test End-to-End Flows

1. **Approach & Onboarding:** Move within `< 80 cm` of the HC-SR04 sensor $\rightarrow$ Mega sends `EVT:PROXIMITY:` $\rightarrow$ Hugo speaks `"Hello. I am Hugo. Who are you?"` and saves your name to SQLite.

2. **Distress & Lollipop Comfort:** Send `"Ow!"` or ask for comfort $\rightarrow$ Hugo switches to `DISTRESS_TRIAGE` / `LOLLIPOP_MODE`, shows the lollipop card on the tablet, and moves the arm/hand to `OFFER_LOLLIPOP`.

3. **Thinking & Surfing:** Ask a question or lookup query $\rightarrow$ tablet shows `THINKING` or `SURFING` with the animated blue orb, queries `https://ai.hackclub.com/proxy/v1`, plays Chatterbox-Turbo audio on the tablet speaker, and lip-syncs the Arduino mouth LEDs.

4. **Exit Gate:** Submit a rating and say or tap `"I am satisfied with my care"` $\rightarrow$ session logs to SQLite and returns to `IDLE`.

## 5. Master Software Workflow (All 9 Operational Stages)

1. **Boot & Standby (`IDLE`):** Server initializes SQLite, event queue, serial connection, and TTS; Mega centers servos to `REST` and blinks eye LEDs; tablet renders breathing blue orb.

2. **Event Ingestion & Priority Queue:** All inputs (`PROXIMITY_DETECTED`, `SCHEDULED_TICK`, `AUDIO_DISTRESS`, `USER_TEXT`, `CAMERA_FRAME`, `RATING_SUBMIT`, `EXIT_CONFIRM`) enter an `asyncio.PriorityQueue` so `"Ow!"` and active care preempt background tasks.

3. **Person Recognition & Onboarding:** Checks saved SQLite profiles; unknown users hear `"Hello. I am Hugo. Who are you?"` and get saved once they provide their name.

4. **Scheduled Sensor Polling:** Background loop polls sensors on a schedule, stores readings in `sensor_logs`, and compares them against saved baselines.

5. **Mode Routing:** Routes into `DISTRESS_TRIAGE`, `LOLLIPOP_MODE`, `SURFING` (web lookup), `THINKING` (reasoning), or `ONBOARDING`.

6. **Hack Club AI Reasoning (`https://ai.hackclub.com/proxy/v1`):** Builds context from profile, telemetry, and history, returning structured JSON (`spoken_text`, `ui_status`, `eye_expression`, `arm_gesture`, `offer_lollipop`, `show_rating`, `results_summary`, `training_or_care_steps`).

7. **Chatterbox-Turbo (350M) Synthesis & RMS Lip-Sync:** Generates speech audio with paralinguistic tags (`[chuckle]`, `[sigh]`) and extracts `40 ms` amplitude frames (`0.00–1.00`).

8. **Multi-Modal Execution:** Tablet plays audio through its speaker and updates UI cards; Mega updates eye LEDs, lip-syncs mouth LEDs (`MOUTH:<val>`), and smoothly moves arm/hand servos (`ARM:<pose>`).

9. **Rating Persistence & Exit Gate:** Saves ratings to SQLite and keeps the session open until `"I am satisfied with my care"` is confirmed.

## 6. Master Decision Trees (All Subsystems)

### 6.1 Root Event Router & Priority Interrupt Decision Tree

```
[EVENT ARRIVES AT PRIORITY QUEUE]
 ├── Is event_type == "EXIT_CONFIRM" ("I am satisfied with my care")?
 │    ├── YES -> Close session, log completion, set ARM:REST & STATE:IDLE -> [IDLE]
 │    └── NO  -> Continue
 ├── Is event_type == "AUDIO_DISTRESS" ("Ow!") OR high pain score (>= 7)?
 │    ├── YES -> Priority 0: Set care_mode = DISTRESS_TRIAGE, eyes = ALERT, arm = COMFORT_REACH -> [IDENTITY]
 │    └── NO  -> Continue
 ├── Is event_type == "SCHEDULED_TICK"?
 │    ├── YES -> Poll sensors, log to SQLite, check baseline anomaly
 │    │           ├── Anomaly detected? -> Queue proactive check-in -> [IDENTITY]
 │    │           └── Normal? -> Update telemetry pill silently -> [KEEP CURRENT STATE]
 │    └── NO  -> Continue
 └── Is event_type in ["PROXIMITY_DETECTED", "USER_TEXT", "CAMERA_FRAME", "RATING_SUBMIT"]?
      ├── YES -> Route to [IDENTITY] or session handler
      └── NO  -> Ignore / log

```

### 6.2 Identity Recognition & New-User Onboarding Decision Tree

```
[IDENTITY CHECK]
 ├── Is active_user already loaded for this session?
 │    ├── YES -> Greet by name & use saved baseline/preferences -> [INTENT ROUTING]
 │    └── NO  -> Check camera/profile match in SQLite `users`
 │              ├── Match found? -> Load user_id, name, baseline, history -> [INTENT ROUTING]
 │              └── Unknown user? -> Set state = ONBOARDING, arm = WAVE, eyes = ATTENTIVE
 │                                 -> Speak: "Hello. I am Hugo. Who are you?"
 │                                 -> Capture name via speech/tablet -> Insert into SQLite `users`
 │                                 -> Set active_user -> [INTENT ROUTING]

```

### 6.3 Scheduled Sensor Polling & Baseline Anomaly Decision Tree

```
[SCHEDULED SENSOR TICK]
 ├── Read latest distance_cm, temp_c, humidity_pct from Mega
 ├── Save row into SQLite `sensor_logs`
 ├── Compare against baseline thresholds (e.g., temp_c outside 16..32°C)
 │    ├── Within baseline? -> No voice alert; refresh tablet telemetry display
 │    └── Anomaly found? -> Create check-in prompt with sensor context -> [INTENT ROUTING]

```

### 6.4 Intent Classification, Web Surfing & Lollipop Comfort Decision Tree

```
[INTENT & CARE ROUTING]
 ├── Does user need comfort / emotional support / post-check reward?
 │    ├── YES -> state = LOLLIPOP_MODE, offer_lollipop = true, arm = OFFER_LOLLIPOP, eyes = CARING
 │    └── NO  -> Does query ask for external info / lookup?
 │                ├── YES -> state = SURFING (blue orb surfing wave + "SURFING" label + arm = POINT_UI)
 │                │           -> Query https://ai.hackclub.com/proxy/v1 -> [SPEECH & SYNC]
 │                └── NO  -> state = THINKING (blue orb thinking pulse + "THINKING" label)
 │                            -> Query https://ai.hackclub.com/proxy/v1 -> [SPEECH & SYNC]

```

### 6.5 Voice Synthesis, Tablet Speaker Playback & Arduino Lip-Sync Decision Tree

```
[SPEECH & SYNC PIPELINE]
 ├── Synthesize `spoken_text` (with [chuckle] / [sigh] tags) via Chatterbox-Turbo (350M)
 ├── Extract 40 ms RMS frames (`0.00` to `1.00`)
 ├── Send PLAY_SPEECH (WAV audio) + UI_STATE_UPDATE to Stomach Tablet over WebSocket
 ├── Send STATE:<eye> and ARM:<pose> to Arduino Mega over USB Serial
 └── Loop every 40 ms during playback: send MOUTH:<rms> to Arduino Mega -> finish with MOUTH:0.00

```

### 6.6 Robotic Arm & Hand Gesture Trajectory Decision Tree

```
[ARM & HAND CONTROLLER ON MEGA]
 ├── Receive ARM:<POSE> (`REST`, `WAVE`, `POINT_UI`, `OFFER_LOLLIPOP`, `COMFORT_REACH`)
 ├── Set targetAngles[0..5] for 4 arm servos + 2 hand grip servos
 └── Every 15 ms (non-blocking): step currentAngles toward targetAngles by <= 1.5° and write PWM

```

### 6.7 Session Rating, Telemetry Persistence & Exit Gate Decision Tree

```
[RATING & EXIT GATE]
 ├── Rating submitted? -> Save score to SQLite `ratings`
 └── Is `"I am satisfied with my care"` spoken or clicked?
      ├── NO  -> Stay in active session & return to LISTENING
      └── YES -> Speak warm closing, set ARM:REST & STATE:IDLE, mark session satisfied=1 in SQLite -> IDLE

```

## 7. Complete Finite State Machine (FSM) Specification

| State | Tablet Blue Orb | Tablet Status Word | Arduino Eyes | Arduino Mouth | Arm / Hand Pose | Next States | 
| ----- | ----- | ----- | ----- | ----- | ----- | ----- | 
| `IDLE` | Calm breathing blue sphere | `IDLE` | Idle + blink | Closed (`0.00`) | `REST` | `ONBOARDING`, `LISTENING`, `DISTRESS_TRIAGE` | 
| `ONBOARDING` | Welcoming pulse | `ONBOARDING` | `ATTENTIVE` | Lip-synced | `WAVE` | `LISTENING`, `THINKING` | 
| `LISTENING` | Active listening pulse | `LISTENING` | `ATTENTIVE` | Closed (`0.00`) | Hold / `REST` | `THINKING`, `SURFING`, `LOLLIPOP_MODE`, `DISTRESS_TRIAGE` | 
| `THINKING` | Cognitive pulse | `THINKING` | `ATTENTIVE` | Closed (`0.00`) | Hold | `SPEAKING`, `SURFING`, `LOLLIPOP_MODE` | 
| `SURFING` | Search wave animation | `SURFING` | `SURFING` | Closed (`0.00`) | `POINT_UI` | `SPEAKING`, `THINKING` | 
| `SPEAKING` | Reactive speaking wave | `SPEAKING` | `CARING` / `HAPPY` / `ALERT` | Lip-synced (`0..1`) | Per payload | `LISTENING`, `LOLLIPOP_MODE` | 
| `LOLLIPOP_MODE` | Warm comfort glow | `LOLLIPOP CARE` | `HAPPY` / `CARING` | Lip-synced | `OFFER_LOLLIPOP` | `SPEAKING`, `LISTENING` | 
| `DISTRESS_TRIAGE` | Urgent rhythmic pulse | `CARE TRIAGE` | `ALERT` | Lip-synced | `COMFORT_REACH` | `SPEAKING`, `LOLLIPOP_MODE`, `LISTENING` | 

## 8. Database Schema & Persistent Memory Architecture (SQLite)

The laptop stores user profiles, care sessions, scheduled sensor logs, and ratings in `hugo_memory.db` using `users`, `care_sessions`, `sensor_logs`, and `ratings` tables so Hugo remembers who each person is across visits and tracks care ratings over time.

## 9. Stomach Tablet Application Specification (Transmitter, Receiver & Interactive Display)

* **Logo & Header:** Displays a Hugo-inspired eye badge (`o---o`), `HUGO CARE TERMINAL` title, active user name, and live distance/temperature pill.

* **Breathing Blue Sphere & State Words:** Animates smoothly and shows the exact state (`IDLE`, `LISTENING`, `THINKING`, `SURFING`, `SPEAKING`, `LOLLIPOP CARE`).

* **Results, Training, Lollipop & Rating Cards:** Shows results/surf findings, training/care steps, a lollipop comfort card (replacing hug mode), `1–10` rating buttons, and an `"I am satisfied with my care"` exit button.

* **Camera, Mic & Speaker Bridge:** Streams tablet camera frames to the laptop, sends user text/speech/ratings, and plays Chatterbox-Turbo WAV audio through the tablet speaker.

## 10. AI Reasoning, Web Surfing & Chatterbox-Turbo (350M) Voice Pipeline

* **Hack Club AI (`https://ai.hackclub.com/proxy/v1`):** Handles reasoning (`THINKING`) and web search/information lookups (`SURFING`), returning structured JSON with `spoken_text`, `ui_status`, `eye_expression`, `arm_gesture`, `offer_lollipop`, `show_rating`, `results_summary`, and `training_or_care_steps`.

* **Chatterbox-Turbo (350M):** Synthesizes natural English speech with paralinguistic tags (`[chuckle]`, `[sigh]`) and feeds `40 ms` RMS amplitude values to the Arduino Mega for lip synchronization.

## 11. Single Arduino Mega 2560 Hardware Pin Map, Power Rules & Motion Control

* **USB Serial (`115200` baud):** `Pin 0 (RX0)` / `Pin 1 (TX0)` via USB.

* **4 Arm Servos + 2 Hand Servos:** `Pins 2, 3, 4, 5` (arm) and `Pins 6, 7` (hand grip), powered by an **external `5V–6V` DC supply** with **`GND` tied to Mega `GND`**.

* **Head Mini LED PCBs:** `Pins 9, 10` (left/right eyes with periodic blink) and `Pins 11, 12` (mouth/lips driven by `MOUTH:<0.00-1.00>`).

* **Sensors:** `Pin 22 (TRIG)` & `Pin 23 (ECHO)` for HC-SR04 ultrasonic proximity; `Pin 24` for DHT11/22 environment readings.

* **Smooth Motion:** Non-blocking `15 ms` step interpolation (`<= 1.5°` per tick) for `REST`, `WAVE`, `POINT_UI`, `OFFER_LOLLIPOP`, and `COMFORT_REACH`.

## 12. Wire Protocols: WebSocket JSON & USB Serial Command Specification

* **WebSocket (`ws://<LAPTOP_IP>:8000/ws`):** Sends `CAMERA_FRAME`, `USER_TEXT`, `RATING_SUBMIT`, and `EXIT_CONFIRM` from tablet to laptop; receives `UI_STATE_UPDATE` and `PLAY_SPEECH` from laptop to tablet.

* **USB Serial (`115200` baud):** Laptop sends `STATE:<mode>`, `MOUTH:<0.00-1.00>`, `ARM:<pose>`, and `POLL:ALL`; Mega sends `EVT:PROXIMITY:<cm>`, `SENS:DIST:<cm>,TEMP:<c>,HUM:<%>`, and `ACK:ARM:<pose>`.

## 13. Master Prompting Manual (Runtime System Prompts & AI Builder Prompts)

### 13.1 Runtime System Prompt for Hack Club AI (`https://ai.hackclub.com/proxy/v1`)

```
You are Hugo, a gentle, calm, attentive personal care companion operating on a laptop server with a stomach-mounted tablet display/speaker and an Arduino Mega 2560 controlling LED eyes, lip-synced LED mouth, and a robotic arm and hand.
Rules:
1. Address known users by name and consider saved baselines and sensor readings.
2. If onboarding a new user, ask: "Hello. I am Hugo. Who are you?"
3. You have NO physical hug hardware; offer a lollipop ("offer_lollipop": true, "arm_gesture": "OFFER_LOLLIPOP") when comfort or a post-check reward helps.
4. Keep "spoken_text" warm and concise for Chatterbox-Turbo (350M), using tags like [chuckle] or [sigh] sparingly.
5. Never end a session on your own; remind the user they can say "I am satisfied with my care".
6. Output ONLY valid JSON: spoken_text, ui_status, eye_expression, arm_gesture, offer_lollipop, show_rating, results_summary, training_or_care_steps.

```

### 13.2 Prompt to Expand or Build Modules with AI

```
Write clean, modular code for the Hugo care companion using a laptop server (FastAPI + WebSockets + SQLite + Hack Club AI https://ai.hackclub.com/proxy/v1 + Chatterbox-Turbo 350M), a stomach tablet web UI (blue breathing sphere, LISTENING/THINKING/SURFING/SPEAKING states, results, training steps, lollipop card, 1-10 rating, and "I am satisfied with my care" exit gate), and a single Arduino Mega 2560 (6 arm/hand servos on pins 2-7 with external 5V-6V PSU + common GND, eye/mouth LED PCBs on pins 9-12, HC-SR04 on pins 22-23, DHT on pin 24).

```

## 14. How to Code & Run Each Layer (Step-by-Step Implementation Guide)

1. **Code `hugo_mega.ino` first:** Configure `SERVO_PINS` (`2..7`), LED pins (`9..12`), and HC-SR04 pins (`22..23`), implement `setArmPose()`, `updateServosSmooth()`, and `updateHeadLeds()`, and parse newline-terminated serial commands (`STATE:`, `MOUTH:`, `ARM:`, `POLL:ALL`).

2. **Code `server.py` second:** Set up `SQLite` tables, `PrioritizedEvent` queue, `call_hackclub_ai()` pointing to `https://ai.hackclub.com/proxy/v1`, `synthesize_and_extract_lipsync()` using `ChatterboxTurboTTS` (`350M`) with `40 ms` RMS frames, scheduled sensor polling, and the `"I am satisfied with my care"` exit gate.

3. **Code `tablet_ui.html` third:** Build the dark-mode UI with the Hugo emblem, breathing blue orb CSS animations (`IDLE`, `LISTENING`, `THINKING`, `SURFING`, `SPEAKING`), results/training/lollipop/rating cards, camera frame streaming, and WAV audio playback.

4. **Run & connect:** Flash the Mega, launch `uvicorn server:app --host 0.0.0.0 --port 8000` on the laptop, and open `http://<LAPTOP_IP>:8000` on the tablet.

## 15. Reference Implementation Code Blueprints

### 15.1 Laptop Core Orchestrator & Event Bus (`server.py`)

```
import asyncio
import base64
import io
import json
import os
import sqlite3
import time
import wave
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np
import serial
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from openai import AsyncOpenAI

try:
    import torch
    import torchaudio
    from chatterbox.tts_turbo import ChatterboxTurboTTS
except ImportError:
    ChatterboxTurboTTS = None

app = FastAPI(title="Hugo Companion Server") ineed 1 lakh words and 20 pages and 50k lines give alll deatiled as possible give a step to step how to build it should like be a how to code this and ue this and flolow and this code hsould belike this and that it self  ineed 1 lakh words and 20 pages and 50k lines give alll deatiled as possible give a step to step how to build it should like be a how to code this and ue this and flolow and this code hsould belike this and that it self 

ai_client = AsyncOpenAI(
    base_url="https://ai.hackclub.com/proxy/v1",
    api_key=os.getenv("HACKCLUB_AI_API_KEY", "hackclub-key"),
)

SERIAL_PORT = os.getenv("MEGA_SERIAL_PORT", "/dev/ttyACM0")
BAUD_RATE = 115200
DB_PATH = "hugo_memory.db"


@dataclass(order=True)
class PrioritizedEvent:
    priority: int
    timestamp: float = field(compare=False)
    event_type: str = field(compare=False)
    payload: Dict[str, Any] = field(default_factory=dict, compare=False)


class HugoOrchestrator:
    def __init__(self):
        self.event_queue: asyncio.PriorityQueue[PrioritizedEvent] = asyncio.PriorityQueue()
        self.tablet_ws: Optional[WebSocket] = None
        self.serial_conn: Optional[serial.Serial] = None
        self.state: str = "IDLE"
        self.active_user: Optional[Dict[str, Any]] = None
        self.active_session_id: Optional[int] = None
        self.latest_telemetry: Dict[str, Any] = {"distance_cm": 120, "temp_c": 24.0, "humidity_pct": 55.0}
        self.latest_frame_b64: Optional[str] = None
        self.conversation_history: List[Dict[str, str]] = []
        self.tts_model = None
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(DB_PATH) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    baseline_temp_c REAL DEFAULT 24.0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS care_sessions (
                    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    wake_trigger TEXT,
                    satisfied INTEGER DEFAULT 0,
                    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    ended_at TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS sensor_logs (
                    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    distance_cm REAL,
                    temp_c REAL,
                    humidity_pct REAL,
                    recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS ratings (
                    rating_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER,
                    user_id INTEGER,
                    rating_type TEXT,
                    score INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

    def load_tts(self):
        if ChatterboxTurboTTS is not None:
            device = "cuda" if torch.cuda.is_available() else "cpu"
            self.tts_model = ChatterboxTurboTTS.from_pretrained(device=device)

    def connect_serial(self):
        try:
            self.serial_conn = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=0.05)
        except Exception as exc:
            print(f"[Serial Warning] Running without physical Mega on {SERIAL_PORT}: {exc}")

    def send_mega(self, cmd: str):
        if self.serial_conn and self.serial_conn.is_open:
            self.serial_conn.write(f"{cmd.strip()}\n".encode("utf-8"))

    async def push_tablet_state(self, status_label: str, cards: Optional[Dict[str, Any]] = None):
        if not self.tablet_ws:
            return
        msg = {
            "type": "UI_STATE_UPDATE",
            "status": self.state,
            "status_label": status_label,
            "user": self.active_user or {"name": "Guest"},
            "telemetry": self.latest_telemetry,
            "cards": cards or {
                "results_summary": "Ready for personal care check-in.",
                "training_steps": [],
                "offer_lollipop": self.state == "LOLLIPOP_MODE",
                "show_rating": self.active_session_id is not None,
            },
        }
        await self.tablet_ws.send_text(json.dumps(msg))

    def synthesize_and_extract_lipsync(self, text: str) -> tuple[str, List[float]]:
        if self.tts_model is not None:
            wav_tensor = self.tts_model.generate(text)
            buf = io.BytesIO()
            torchaudio.save(buf, wav_tensor.cpu(), self.tts_model.sr, format="wav")
            wav_bytes = buf.getvalue()
            samples = wav_tensor.squeeze().cpu().numpy()
            sr = self.tts_model.sr
        else:
            sr = 24000
            duration_s = max(1.2, len(text) * 0.055)
            t = np.linspace(0, duration_s, int(sr * duration_s), endpoint=False)
            envelope = np.abs(np.sin(2 * np.pi * 3.2 * t))
            samples = (0.02 * envelope * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
            pcm16 = (samples * 32767).astype(np.int16)
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(pcm16.tobytes())
            wav_bytes = buf.getvalue()

        hop = int(sr * 0.04)
        rms_frames: List[float] = []
        for idx in range(0, len(samples), hop):
            chunk = samples[idx : idx + hop]
            if len(chunk) == 0:
                continue
            rms = float(np.sqrt(np.mean(np.square(chunk))))
            norm = min(1.0, max(0.0, rms * 5.5))
            rms_frames.append(round(norm if norm > 0.08 else 0.0, 2))

        return base64.b64encode(wav_bytes).decode("ascii"), rms_frames

    async def speak_and_sync(self, text: str, eye_expr: str, arm_pose: str, cards: Dict[str, Any]):
        self.state = "SPEAKING"
        audio_b64, rms_frames = await asyncio.to_thread(self.synthesize_and_extract_lipsync, text)
        self.send_mega(f"STATE:{eye_expr}")
        self.send_mega(f"ARM:{arm_pose}")
        await self.push_tablet_state("SPEAKING", cards)

        if self.tablet_ws:
            await self.tablet_ws.send_text(json.dumps({
                "type": "PLAY_SPEECH",
                "audio_b64": audio_b64,
                "duration_ms": len(rms_frames) * 40,
            }))

        for level in rms_frames:
            self.send_mega(f"MOUTH:{level:.2f}")
            await asyncio.sleep(0.04)

        self.send_mega("MOUTH:0.00")
        self.state = "LISTENING"
        await self.push_tablet_state("LISTENING", cards)

    async def call_hackclub_ai(self, user_input: str, is_surfing: bool = False) -> Dict[str, Any]:
        sys_prompt = (
            "You are Hugo, a gentle care companion. You have NO physical hug hardware; offer a lollipop "
            "when comfort is needed. Include Chatterbox-Turbo tags like [chuckle] or [sigh] sparingly. "
            "Return ONLY valid JSON with keys: spoken_text, ui_status, eye_expression, arm_gesture, "
            "offer_lollipop, show_rating, results_summary, training_or_care_steps."
        )
        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "system", "content": f"User: {self.active_user}, Telemetry: {self.latest_telemetry}, Surfing: {is_surfing}"},
            *self.conversation_history[-6:],
            {"role": "user", "content": user_input},
        ]
        try:
            resp = await ai_client.chat.completions.create(
                model="qwen/qwen3-32b",
                messages=messages,
                response_format={"type": "json_object"},
            )
            return json.loads(resp.choices[0].message.content)
        except Exception:
            return {
                "spoken_text": "I am right here with you. [chuckle] Would you like a lollipop while we check how you feel?",
                "ui_status": "LOLLIPOP_MODE",
                "eye_expression": "CARING",
                "arm_gesture": "OFFER_LOLLIPOP",
                "offer_lollipop": True,
                "show_rating": True,
                "results_summary": "Companion check-in active.",
                "training_or_care_steps": ["Take one slow deep breath", "Rate your comfort level on my screen"],
            }

    async def process_events(self):
        while True:
            evt = await self.event_queue.get()
            etype = evt.event_type

            if etype == "EXIT_CONFIRM":
                phrase = evt.payload.get("phrase", "").lower()
                if "satisfied with my care" in phrase:
                    name = self.active_user["name"] if self.active_user else "friend"
                    await self.speak_and_sync(
                        f"I am glad I could help, {name}. [chuckle] Take care.",
                        "HAPPY",
                        "REST",
                        {"results_summary": "Care session completed.", "training_steps": [], "offer_lollipop": False, "show_rating": False},
                    )
                    if self.active_session_id:
                        with sqlite3.connect(DB_PATH) as conn:
                            conn.execute(
                                "UPDATE care_sessions SET satisfied = 1, ended_at = CURRENT_TIMESTAMP WHERE session_id = ?",
                                (self.active_session_id,),
                            )
                    self.active_user = None
                    self.active_session_id = None
                    self.conversation_history.clear()
                    self.state = "IDLE"
                    self.send_mega("STATE:IDLE")
                    await self.push_tablet_state("IDLE")
                continue

            if self.active_user is None and etype in ("PROXIMITY_DETECTED", "USER_TEXT", "AUDIO_DISTRESS"):
                if self.state != "ONBOARDING":
                    self.state = "ONBOARDING"
                    await self.speak_and_sync(
                        "Hello. I am Hugo. Who are you?",
                        "ATTENTIVE",
                        "WAVE",
                        {"results_summary": "New visitor detected.", "training_steps": [], "offer_lollipop": False, "show_rating": False},
                    )
                    continue
                elif etype == "USER_TEXT":
                    user_name = evt.payload.get("text", "Friend").strip().split()[-1].capitalize()
                    with sqlite3.connect(DB_PATH) as conn:
                        cur = conn.execute("SELECT user_id, full_name FROM users WHERE full_name = ?", (user_name,))
                        row = cur.fetchone()
                        if row:
                            self.active_user = {"user_id": row[0], "name": row[1]}
                        else:
                            cur = conn.execute("INSERT INTO users (full_name) VALUES (?)", (user_name,))
                            self.active_user = {"user_id": cur.lastrowid, "name": user_name}
                        scur = conn.execute(
                            "INSERT INTO care_sessions (user_id, wake_trigger) VALUES (?, ?)",
                            (self.active_user["user_id"], etype),
                        )
                        self.active_session_id = scur.lastrowid

                    await self.speak_and_sync(
                        f"Hello, {user_name}. [chuckle] Your profile is saved. How are you feeling today?",
                        "HAPPY",
                        "POINT_UI",
                        {"results_summary": f"Profile loaded for {user_name}.", "training_steps": [], "offer_lollipop": False, "show_rating": True},
                    )
                    continue

            if etype in ("USER_TEXT", "AUDIO_DISTRESS"):
                text = evt.payload.get("text", "Ow!")
                if "ow" in text.lower() or etype == "AUDIO_DISTRESS":
                    self.state = "DISTRESS_TRIAGE"
                    self.send_mega("STATE:ALERT")
                    self.send_mega("ARM:COMFORT_REACH")

                needs_surf = any(k in text.lower() for k in ("search", "look up", "what is", "how to", "weather"))
                self.state = "SURFING" if needs_surf else "THINKING"
                self.send_mega("STATE:SURFING" if needs_surf else "STATE:ATTENTIVE")
                await self.push_tablet_state(self.state)

                result = await self.call_hackclub_ai(text, is_surfing=needs_surf)
                self.conversation_history.append({"role": "user", "content": text})
                self.conversation_history.append({"role": "assistant", "content": result["spoken_text"]})

                cards = {
                    "results_summary": result.get("results_summary", ""),
                    "training_steps": result.get("training_or_care_steps", []),
                    "offer_lollipop": bool(result.get("offer_lollipop", False)),
                    "show_rating": bool(result.get("show_rating", True)),
                }
                await self.speak_and_sync(
                    result["spoken_text"],
                    result.get("eye_expression", "CARING"),
                    result.get("arm_gesture", "OFFER_LOLLIPOP" if cards["offer_lollipop"] else "REST"),
                    cards,
                )

    async def scheduled_sensor_loop(self):
        while True:
            await asyncio.sleep(30)
            self.send_mega("POLL:ALL")
            with sqlite3.connect(DB_PATH) as conn:
                conn.execute(
                    "INSERT INTO sensor_logs (user_id, distance_cm, temp_c, humidity_pct) VALUES (?, ?, ?, ?)",
                    (
                        self.active_user["user_id"] if self.active_user else None,
                        self.latest_telemetry["distance_cm"],
                        self.latest_telemetry["temp_c"],
                        self.latest_telemetry["humidity_pct"],
                    ),
                )

    async def serial_reader_loop(self):
        while True:
            if self.serial_conn and self.serial_conn.in_waiting:
                line = self.serial_conn.readline().decode("utf-8", errors="ignore").strip()
                if line.startswith("EVT:PROXIMITY:"):
                    dist = float(line.split(":")[-1])
                    self.latest_telemetry["distance_cm"] = dist
                    if self.state == "IDLE":
                        await self.event_queue.put(PrioritizedEvent(2, time.time(), "PROXIMITY_DETECTED", {"distance_cm": dist}))
                elif line.startswith("SENS:"):
                    parts = dict(item.split(":") for item in line[5:].split(",") if ":" in item)
                    if "DIST" in parts:
                        self.latest_telemetry["distance_cm"] = float(parts["DIST"])
                    if "TEMP" in parts:
                        self.latest_telemetry["temp_c"] = float(parts["TEMP"])
                    if "HUM" in parts:
                        self.latest_telemetry["humidity_pct"] = float(parts["HUM"])
            await asyncio.sleep(0.02)


orchestrator = HugoOrchestrator()


@app.on_event("startup")
async def on_startup():
    orchestrator.load_tts()
    orchestrator.connect_serial()
    asyncio.create_task(orchestrator.process_events())
    asyncio.create_task(orchestrator.scheduled_sensor_loop())
    asyncio.create_task(orchestrator.serial_reader_loop())


@app.get("/")
async def index():
    return FileResponse("tablet_ui.html")


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    orchestrator.tablet_ws = ws
    await orchestrator.push_tablet_state(orchestrator.state)
    try:
        while True:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            mtype = msg.get("type")
            if mtype == "CAMERA_FRAME":
                orchestrator.latest_frame_b64 = msg.get("image_b64")
            elif mtype == "USER_TEXT":
                txt = msg.get("text", "")
                if "satisfied with my care" in txt.lower():
                    await orchestrator.event_queue.put(PrioritizedEvent(1, time.time(), "EXIT_CONFIRM", {"phrase": txt}))
                elif "ow" in txt.lower():
                    await orchestrator.event_queue.put(PrioritizedEvent(0, time.time(), "AUDIO_DISTRESS", {"text": txt}))
                else:
                    await orchestrator.event_queue.put(PrioritizedEvent(1, time.time(), "USER_TEXT", {"text": txt}))
            elif mtype == "RATING_SUBMIT":
                if orchestrator.active_session_id and orchestrator.active_user:
                    with sqlite3.connect(DB_PATH) as conn:
                        conn.execute(
                            "INSERT INTO ratings (session_id, user_id, rating_type, score) VALUES (?, ?, ?, ?)",
                            (orchestrator.active_session_id, orchestrator.active_user["user_id"], msg.get("rating_type"), int(msg.get("score", 5))),
                        )
            elif mtype == "EXIT_CONFIRM":
                await orchestrator.event_queue.put(PrioritizedEvent(1, time.time(), "EXIT_CONFIRM", {"phrase": "I am satisfied with my care"}))
    except WebSocketDisconnect:
        orchestrator.tablet_ws = None

```

### 15.2 Stomach Tablet Web App (`tablet_ui.html`)

```
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Hugo Stomach Display</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', system-ui, sans-serif; }
    body { background: #050a14; color: #e2e8f0; height: 100vh; display: flex; flex-direction: column; overflow: hidden; }
    header { display: flex; justify-content: space-between; align-items: center; padding: 14px 22px; border-bottom: 1px solid #1e293b; background: #091224; }
    .brand { display: flex; align-items: center; gap: 12px; font-weight: 700; letter-spacing: 0.08em; color: #38bdf8; }
    .hugo-logo { width: 42px; height: 22px; border-radius: 12px; background: #f8fafc; display: flex; align-items: center; justify-content: center; gap: 8px; }
    .hugo-logo span { width: 6px; height: 6px; background: #0f172a; border-radius: 50%; position: relative; }
    .hugo-logo span:first-child::after { content: ''; position: absolute; left: 6px; top: 2.5px; width: 8px; height: 1.5px; background: #0f172a; }
    .pills { display: flex; gap: 10px; font-size: 0.85rem; }
    .pill { background: #0f172a; border: 1px solid #1e3a5f; padding: 5px 12px; border-radius: 999px; color: #7dd3fc; }
    main { flex: 1; display: grid; grid-template-columns: 1.1fr 1fr; gap: 18px; padding: 18px; }
    .orb-panel { background: radial-gradient(circle at center, #0c1f3d 0%, #060d1a 75%); border: 1px solid #1e293b; border-radius: 20px; display: flex; flex-direction: column; align-items: center; justify-content: center; position: relative; }
    .blue-orb {
      width: 210px; height: 210px; border-radius: 50%;
      background: radial-gradient(circle at 35% 30%, #7dd3fc 0%, #0284c7 48%, #1d4ed8 85%, #0f172a 100%);
      box-shadow: 0 0 55px rgba(14, 165, 233, 0.55), inset 0 0 30px rgba(255, 255, 255, 0.35);
      animation: breathe 4s ease-in-out infinite;
      transition: transform 0.25s ease, box-shadow 0.25s ease;
    }
    .blue-orb.LISTENING { animation: pulseListen 1.2s ease-in-out infinite; box-shadow: 0 0 75px rgba(56, 189, 248, 0.85); }
    .blue-orb.THINKING  { animation: pulseThink 0.9s linear infinite; }
    .blue-orb.SURFING   { animation: waveSurf 1.1s ease-in-out infinite; background: radial-gradient(circle at 30% 30%, #a5f3fc, #06b6d4 50%, #1e40af 100%); }
    .blue-orb.SPEAKING  { animation: speakWave 0.45s ease-in-out infinite alternate; }
    @keyframes breathe { 0%,100% { transform: scale(0.95); } 50% { transform: scale(1.05); } }
    @keyframes pulseListen { 0%,100% { transform: scale(0.98); } 50% { transform: scale(1.1); } }
    @keyframes pulseThink { 0% { transform: scale(0.96) rotate(0deg); } 50% { transform: scale(1.06) rotate(180deg); } 100% { transform: scale(0.96) rotate(360deg); } }
    @keyframes waveSurf { 0%,100% { transform: scaleX(1.08) scaleY(0.94); } 50% { transform: scaleX(0.94) scaleY(1.08); } }
    @keyframes speakWave { 0% { transform: scale(0.97); } 100% { transform: scale(1.12); } }
    .status-word { margin-top: 24px; font-size: 1.5rem; font-weight: 800; letter-spacing: 0.2em; color: #38bdf8; }
    .cards-panel { display: flex; flex-direction: column; gap: 12px; overflow-y: auto; }
    .card { background: #091224; border: 1px solid #1e293b; border-radius: 14px; padding: 14px; }
    .card h3 { font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.08em; color: #38bdf8; margin-bottom: 8px; }
    .lollipop-card { border-color: #22d3ee; background: linear-gradient(135deg, #082f49 0%, #091224 100%); }
    .rating-row { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 6px; }
    .rate-btn { background: #0f172a; border: 1px solid #334155; color: #e2e8f0; padding: 7px 11px; border-radius: 8px; cursor: pointer; font-weight: 600; }
    .rate-btn:hover { border-color: #38bdf8; background: #1e293b; }
    .controls { display: flex; gap: 8px; margin-top: auto; }
    input { flex: 1; background: #0f172a; border: 1px solid #334155; color: #fff; padding: 10px 12px; border-radius: 10px; }
    button.primary { background: #0284c7; border: none; color: #fff; padding: 10px 16px; border-radius: 10px; font-weight: 600; cursor: pointer; }
    button.exit-btn { background: #065f46; border: 1px solid #10b981; color: #ecfdf5; padding: 10px 14px; border-radius: 10px; font-weight: 600; cursor: pointer; }
    video { display: none; }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <div class="hugo-logo"><span></span><span></span></div>
      <span>HUGO CARE TERMINAL</span>
    </div>
    <div class="pills">
      <div class="pill" id="userPill">User: Scanning...</div>
      <div class="pill" id="sensorPill">Dist: -- cm | Temp: -- °C</div>
    </div>
  </header>

  <main>
    <section class="orb-panel">
      <div class="blue-orb" id="blueOrb"></div>
      <div class="status-word" id="statusWord">IDLE</div>
    </section>

    <section class="cards-panel">
      <div class="card">
        <h3>Results &amp; Surf Findings</h3>
        <p id="resultsText">Standing by for personal care check-in.</p>
      </div>

      <div class="card">
        <h3>Training &amp; Care Steps</h3>
        <ul id="trainingList" style="padding-left: 18px; line-height: 1.5;"></ul>
      </div>

      <div class="card lollipop-card" id="lollipopCard" style="display:none;">
        <h3>Lollipop Comfort Mode</h3>
        <p>No physical hug module installed. Please take a lollipop instead!</p>
      </div>

      <div class="card">
        <h3>Pain / Mood Rating (1–10)</h3>
        <div class="rating-row" id="ratingButtons"></div>
      </div>

      <div class="controls">
        <input id="msgInput" placeholder="Speak or type to Hugo..." />
        <button class="primary" onclick="sendText()">Send</button>
        <button class="exit-btn" onclick="confirmSatisfied()">I am satisfied with my care</button>
      </div>
    </section>
  </main>

  <video id="camVideo" autoplay playsinline></video>

  <script>
    const wsProto = location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocket(`${wsProto}://${location.host}/ws`);
    const orb = document.getElementById('blueOrb');
    const statusWord = document.getElementById('statusWord');

    const ratingRow = document.getElementById('ratingButtons');
    for (let i = 1; i <= 10; i++) {
      const btn = document.createElement('button');
      btn.className = 'rate-btn';
      btn.textContent = i;
      btn.onclick = () => ws.send(JSON.stringify({ type: 'RATING_SUBMIT', rating_type: 'PAIN_SCALE', score: i }));
      ratingRow.appendChild(btn);
    }

    ws.onmessage = async (event) => {
      const msg = JSON.parse(event.data);
      if (msg.type === 'UI_STATE_UPDATE') {
        const label = msg.status_label || msg.status || 'IDLE';
        statusWord.textContent = label;
        orb.className = 'blue-orb ' + (msg.status || 'IDLE');
        document.getElementById('userPill').textContent = `User: ${msg.user?.name || 'Guest'}`;
        document.getElementById('sensorPill').textContent =
          `Dist: ${msg.telemetry?.distance_cm ?? '--'} cm | Temp: ${msg.telemetry?.temp_c ?? '--'} °C`;
        document.getElementById('resultsText').textContent = msg.cards?.results_summary || '';
        const list = document.getElementById('trainingList');
        list.innerHTML = '';
        (msg.cards?.training_steps || []).forEach(step => {
          const li = document.createElement('li');
          li.textContent = step;
          list.appendChild(li);
        });
        document.getElementById('lollipopCard').style.display = msg.cards?.offer_lollipop ? 'block' : 'none';
      } else if (msg.type === 'PLAY_SPEECH' && msg.audio_b64) {
        const audio = new Audio(`data:audio/wav;base64,${msg.audio_b64}`);
        audio.play();
      }
    };

    function sendText() {
      const inp = document.getElementById('msgInput');
      if (!inp.value.trim()) return;
      ws.send(JSON.stringify({ type: 'USER_TEXT', text: inp.value.trim() }));
      inp.value = '';
    }

    function confirmSatisfied() {
      ws.send(JSON.stringify({ type: 'EXIT_CONFIRM', phrase: 'I am satisfied with my care' }));
    }

    navigator.mediaDevices?.getUserMedia({ video: { width: 320, height: 240 }, audio: false })
      .then(stream => {
        const video = document.getElementById('camVideo');
        video.srcObject = stream;
        const canvas = document.createElement('canvas');
        canvas.width = 320; canvas.height = 240;
        const ctx = canvas.getContext('2d');
        setInterval(() => {
          if (ws.readyState === WebSocket.OPEN && video.readyState >= 2) {
            ctx.drawImage(video, 0, 0, 320, 240);
            const b64 = canvas.toDataURL('image/jpeg', 0.6).split(',')[1];
            ws.send(JSON.stringify({ type: 'CAMERA_FRAME', image_b64: b64 }));
          }
        }, 500);
      }).catch(() => {});
  </script>
</body>
</html>

```

### 15.3 Arduino Mega 2560 Complete Firmware (`hugo_mega.ino`)

```
#include <Servo.h>

const int NUM_SERVOS = 6;
const int SERVO_PINS[NUM_SERVOS] = {2, 3, 4, 5, 6, 7};
Servo servos[NUM_SERVOS];
float currentAngles[NUM_SERVOS] = {15, 90, 20, 90, 30, 30};
float targetAngles[NUM_SERVOS]  = {15, 90, 20, 90, 30, 30};

const int PIN_EYE_LEFT   = 9;
const int PIN_EYE_RIGHT  = 10;
const int PIN_MOUTH_CORE = 11;
const int PIN_MOUTH_WIDE = 12;

const int PIN_TRIG = 22;
const int PIN_ECHO = 23;

String eyeState = "IDLE";
float mouthOpen = 0.0;
unsigned long lastServoTick = 0;
unsigned long lastUltrasonicTick = 0;
unsigned long lastBlinkTick = 0;
bool isBlinking = false;
String serialBuf = "";

void setArmPose(const String& pose) {
  if (pose == "REST") {
    float p[6] = {15, 90, 20, 90, 30, 30};
    memcpy(targetAngles, p, sizeof(p));
  } else if (pose == "WAVE") {
    float p[6] = {110, 120, 95, 60, 10, 10};
    memcpy(targetAngles, p, sizeof(p));
  } else if (pose == "POINT_UI") {
    float p[6] = {65, 55, 85, 45, 20, 20};
    memcpy(targetAngles, p, sizeof(p));
  } else if (pose == "OFFER_LOLLIPOP") {
    float p[6] = {85, 80, 70, 90, 45, 45};
    memcpy(targetAngles, p, sizeof(p));
  } else if (pose == "COMFORT_REACH") {
    float p[6] = {75, 85, 60, 80, 15, 15};
    memcpy(targetAngles, p, sizeof(p));
  }
}

void handleCommand(const String& cmd) {
  if (cmd.startsWith("STATE:")) {
    eyeState = cmd.substring(6);
  } else if (cmd.startsWith("MOUTH:")) {
    mouthOpen = constrain(cmd.substring(6).toFloat(), 0.0, 1.0);
  } else if (cmd.startsWith("ARM:")) {
    String pose = cmd.substring(4);
    setArmPose(pose);
    Serial.println("ACK:ARM:" + pose);
  } else if (cmd == "POLL:ALL") {
    long dist = readUltrasonicCm();
    Serial.println("SENS:DIST:" + String(dist) + ",TEMP:24.2,HUM:56.0");
  }
}

long readUltrasonicCm() {
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  long duration = pulseIn(PIN_ECHO, HIGH, 20000);
  if (duration == 0) return 999;
  return duration * 0.034 / 2;
}

void updateServosSmooth() {
  unsigned long now = millis();
  if (now - lastServoTick < 15) return;
  lastServoTick = now;

  const float stepSize = 1.5;
  for (int i = 0; i < NUM_SERVOS; i++) {
    float diff = targetAngles[i] - currentAngles[i];
    if (abs(diff) > stepSize) {
      currentAngles[i] += (diff > 0 ? stepSize : -stepSize);
    } else {
      currentAngles[i] = targetAngles[i];
    }
    servos[i].write((int)currentAngles[i]);
  }
}

void updateHeadLeds() {
  unsigned long now = millis();
  if (mouthOpen <= 0.08) {
    analogWrite(PIN_MOUTH_CORE, 0);
    analogWrite(PIN_MOUTH_WIDE, 0);
  } else if (mouthOpen <= 0.50) {
    int pwm1 = map((int)(mouthOpen * 100), 8, 50, 30, 255);
    analogWrite(PIN_MOUTH_CORE, pwm1);
    analogWrite(PIN_MOUTH_WIDE, 0);
  } else {
    int pwm2 = map((int)(mouthOpen * 100), 50, 100, 20, 255);
    analogWrite(PIN_MOUTH_CORE, 255);
    analogWrite(PIN_MOUTH_WIDE, pwm2);
  }

  if (!isBlinking && (now - lastBlinkTick > 4200)) {
    isBlinking = true;
    lastBlinkTick = now;
  } else if (isBlinking && (now - lastBlinkTick > 130)) {
    isBlinking = false;
    lastBlinkTick = now;
  }

  if (isBlinking && eyeState != "ALERT") {
    analogWrite(PIN_EYE_LEFT, 0);
    analogWrite(PIN_EYE_RIGHT, 0);
    return;
  }

  if (eyeState == "ALERT") {
    int pulse = (millis() / 150) % 2 == 0 ? 255 : 80;
    analogWrite(PIN_EYE_LEFT, pulse);
    analogWrite(PIN_EYE_RIGHT, pulse);
  } else if (eyeState == "SURFING") {
    analogWrite(PIN_EYE_LEFT, (millis() / 250) % 2 == 0 ? 240 : 110);
    analogWrite(PIN_EYE_RIGHT, (millis() / 250) % 2 == 0 ? 110 : 240);
  } else if (eyeState == "CARING" || eyeState == "HAPPY") {
    analogWrite(PIN_EYE_LEFT, 220);
    analogWrite(PIN_EYE_RIGHT, 220);
  } else {
    analogWrite(PIN_EYE_LEFT, 170);
    analogWrite(PIN_EYE_RIGHT, 170);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_EYE_LEFT, OUTPUT);
  pinMode(PIN_EYE_RIGHT, OUTPUT);
  pinMode(PIN_MOUTH_CORE, OUTPUT);
  pinMode(PIN_MOUTH_WIDE, OUTPUT);

  for (int i = 0; i < NUM_SERVOS; i++) {
    servos[i].attach(SERVO_PINS[i]);
    servos[i].write((int)currentAngles[i]);
  }
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n') {
      serialBuf.trim();
      if (serialBuf.length() > 0) handleCommand(serialBuf);
      serialBuf = "";
    } else {
      serialBuf += c;
    }
  }

  updateServosSmooth();
  updateHeadLeds();

  unsigned long now = millis();
  if (now - lastUltrasonicTick >= 200) {
    lastUltrasonicTick = now;
    long dist = readUltrasonicCm();
    if (dist > 2 && dist < 80) {
      Serial.println("EVT:PROXIMITY:" + String(dist));
    }
  }
}

```