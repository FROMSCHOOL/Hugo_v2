# Hugo Personal Care Companion: Master QA, Integration Testing & Defect-Resolution Engineering Manual

**Document Role:** End-to-End Test Plan, Failure-Mode Runbook, Troubleshooting Playbook & `tasks.md` Defect-Tracking Workflow  
**Target System:** Laptop Central Server + Stomach Tablet Wireless I/O & UI + Single Arduino Mega 2560 (Head LED Eyes/Mouth + Robotic Arm/Hand + Ultrasonic/DHT Sensors) + Hack Club AI (`https://ai.hackclub.com/proxy/v1`) + Chatterbox-Turbo (350M)  
**Target Audience:** Software & Systems Engineer Building, Validating, Debugging, and Hardening the Hugo System  
**Strict Rule:** Zero raw source code dumps—pure operational, diagnostic, verification, and defect-resolution instructions.

---

## Table of Contents

1. [Purpose, Testing Philosophy & Engineering Rules](#1-purpose-testing-philosophy--engineering-rules)
2. [How to Use `tasks.md` for Bug Logging, Triage & Self-Correction](#2-how-to-use-tasksmd-for-bug-logging-triage--self-correction)
3. [Pre-Flight Environment & Dependency Verification Checklist](#3-pre-flight-environment--dependency-verification-checklist)
4. [Phase 1 Testing: Single Arduino Mega 2560, Sensors, LEDs & Robotic Arm/Hand](#4-phase-1-testing-single-arduino-mega-2560-sensors-leds--robotic-armhand)
5. [Phase 2 Testing: Laptop Event Bus, Priority Queue & USB Serial Bridge](#5-phase-2-testing-laptop-event-bus-priority-queue--usb-serial-bridge)
6. [Phase 3 Testing: Stomach Tablet Wireless Bridge, Camera, Mic, Speaker & Blue Sphere UI](#6-phase-3-testing-stomach-tablet-wireless-bridge-camera-mic-speaker--blue-sphere-ui)
7. [Phase 4 Testing: Person Recognition, New-User Onboarding & SQLite Memory](#7-phase-4-testing-person-recognition-new-user-onboarding--sqlite-memory)
8. [Phase 5 Testing: Scheduled Sensor Polling & Baseline Anomaly Alerts](#8-phase-5-testing-scheduled-sensor-polling--baseline-anomaly-alerts)
9. [Phase 6 Testing: Hack Club AI Reasoning, Web Surfing (`SURFING`) & Lollipop Comfort Mode](#9-phase-6-testing-hack-club-ai-reasoning-web-surfing-surfing--lollipop-comfort-mode)
10. [Phase 7 Testing: Chatterbox-Turbo (350M) Voice Synthesis & Lip-Sync Alignment](#10-phase-7-testing-chatterbox-turbo-350m-voice-synthesis--lip-sync-alignment)
11. [Phase 8 Testing: Ratings Capture, Session Persistence & Mandatory Exit Gate](#11-phase-8-testing-ratings-capture-session-persistence--mandatory-exit-gate)
12. [Phase 9 Testing: Full End-to-End Integration, Stress & Chaos Scenarios](#12-phase-9-testing-full-end-to-end-integration-stress--chaos-scenarios)
13. [Comprehensive Failure-Mode Diagnosis & Root-Cause Resolution Playbook](#13-comprehensive-failure-mode-diagnosis--root-cause-resolution-playbook)
14. [Release Sign-Off Criteria & Production Readiness Gate](#14-release-sign-off-criteria--production-readiness-gate)

---

## 1. Purpose, Testing Philosophy & Engineering Rules

### 1.1 Why This Manual Exists
Building a multi-modal robotic companion across three physically separated nodes—a **laptop central server**, a **stomach-mounted wireless tablet**, and a **single Arduino Mega 2560**—creates subtle timing, network, power, and state-machine bugs that never appear when testing modules in isolation. A servo brownout can reset the Mega mid-sentence; acoustic feedback from the tablet speaker can trigger Hugo's own `"Ow!"` listener; a malformed JSON reply from an AI endpoint can freeze the stomach UI in `THINKING`; or a race condition in the priority queue can cause a scheduled sensor tick to overwrite an active lollipop comfort session.

This manual gives the software engineer a **deterministic, step-by-step verification and repair workflow**. Every test case specifies exact preconditions, stimulus steps, expected observable outcomes across all three hardware/software layers, and mandatory logging rules into `tasks.md` whenever reality diverges from expectation.

### 1.2 Core Engineering Testing Principles
1. **Bottom-Up Isolation Before Full Integration:** Never debug AI prompts, tablet WebSockets, and servo PWM timing at the same time. Validate Layer 1 (Arduino Mega + sensors + actuators), then Layer 2 (Laptop event loop + SQLite + serial bridge), then Layer 3 (Stomach tablet UI + media streaming), then Layer 4 (Hack Club AI + Chatterbox-Turbo 350M), and finally full multi-modal loops.
2. **Every Failure Must Be Written to `tasks.md` Immediately:** Do not rely on memory or ad-hoc terminal fixes. Whenever any test fails, exhibits latency spikes, drops frames, jitters servos, or violates state transitions, record it in `tasks.md` before changing a single line of logic.
3. **Verify the Fix Against Regressions:** Closing a task in `tasks.md` requires not only re-running the failed test case, but also re-running all upstream and downstream dependent tests in the same phase.
4. **Respect Hardware & Scope Boundaries During Testing:**
   * Verify **no Raspberry Pi** or dedicated HDMI belly monitor is assumed anywhere in configuration files.
   * Verify **no VL53L0X ToF** or **non-contact IR thermometer** dependencies exist; all proximity checks must pass using the **HC-SR04 ultrasonic** (or IR obstacle) sensor, and environmental checks must pass using **DHT11/DHT22**.
   * Verify **no physical hug hardware** is expected; all comfort/reward flows must validate **Lollipop Mode** (`offer_lollipop`, tablet lollipop card, and robotic arm/hand `OFFER_LOLLIPOP` gesture).
   * Verify session closure is **strictly blocked** until `"I am satisfied with my care"` is spoken or confirmed.

---

## 2. How to Use `tasks.md` for Bug Logging, Triage & Self-Correction

### 2.1 Mandatory `tasks.md` Workflow Loop
Whenever you encounter an error, warning, visual glitch, audio delay, or unexpected state transition during testing, execute this exact six-step loop:

1. **Halt Feature Advancement:** Pause moving to the next test phase as soon as a reproducible defect is observed.
2. **Capture Exact Evidence:** Record the timestamp, active system state (`IDLE`, `ONBOARDING`, `LISTENING`, `THINKING`, `SURFING`, `SPEAKING`, `LOLLIPOP_MODE`, `DISTRESS_TRIAGE`), exact input stimulus, laptop server logs, tablet browser console output, and Arduino Mega serial output.
3. **Write Structured Entry in `tasks.md`:** Add a new ticket under the `## Open Defects` section of `tasks.md` using the standardized schema below.
4. **Perform Root-Cause Analysis (RCA):** Classify the defect into one of seven categories:
   * `RC-HW-PWR`: Power rail sag, missing common ground, or servo current spike.
   * `RC-SER-PROTO`: Serial framing error, buffer overflow, baud mismatch, or non-blocking timing stall.
   * `RC-NET-WS`: Wi-Fi latency, WebSocket disconnect, binary/base64 payload bloat, or CORS/permission block.
   * `RC-FSM-RACE`: Event queue priority inversion, overlapping audio playback, or stuck state transition.
   * `RC-ID-DB`: Face/voice threshold mismatch, duplicate user creation, or SQLite lock/schema error.
   * `RC-AI-TTS`: Hack Club AI JSON schema drift, web-surfing timeout, or Chatterbox-Turbo (350M) synthesis/lip-sync lag.
   * `RC-UI-UX`: Blue sphere animation stall, missing status label, unreadable card layout, or broken rating/exit button.
5. **Apply Minimal, Targeted Correction:** Fix the root cause cleanly without breaking adjacent interfaces.
6. **Re-Test, Document Resolution & Move to Completed:** Re-run the exact reproduction steps plus regression checks. Once verified passing 3 consecutive times, fill in the **Resolution Summary** and **Verification Evidence** fields in `tasks.md` and move the ticket to `## Resolved & Verified Tasks`.

### 2.2 Standard Ticket Format Inside `tasks.md`
Every defect written to `tasks.md` must follow this structure so any engineer (or AI coding assistant) can inspect, solve, and audit it without ambiguity:

* **Task ID:** `TASK-XXX` (sequential, e.g., `TASK-001`)
* **Severity:** `CRITICAL` (blocks boot/safety/core loop) | `HIGH` (breaks major feature) | `MEDIUM` (degrades UX/timing) | `LOW` (cosmetic/minor polish)
* **Subsystem:** `MEGA_FIRMWARE` | `LAPTOP_BUS` | `TABLET_APP` | `IDENTITY_DB` | `HACKCLUB_AI` | `CHATTERBOX_TTS` | `ARM_MOTION`
* **Test Case ID Where Found:** e.g., `TC-04.2`
* **Symptom Description:** Clear statement of what went wrong versus what was expected.
* **Reproduction Steps:** Numbered steps from `IDLE` that reliably trigger the failure.
* **Observed Telemetry / Logs:** Exact serial lines, HTTP/WS status codes, or UI state shown.
* **Root-Cause Category & Diagnosis:** Technical explanation of why the defect occurred.
* **Corrective Action Taken:** Exact architectural, configuration, timing, or prompt adjustment applied.
* **Regression Verification:** Confirmation of 3/3 clean test passes and status (`OPEN` $\rightarrow$ `IN_PROGRESS` $\rightarrow$ `RESOLVED`).

---

## 3. Pre-Flight Environment & Dependency Verification Checklist

Before running Phase 1 tests, complete every item below. If any check fails, log it in `tasks.md` and resolve it first.

| Check ID | Verification Target | Exact Inspection Procedure | Pass Criteria |
| :--- | :--- | :--- | :--- |
| `PRE-01` | Laptop Python Environment | Verify Python 3.10+ virtual environment is active and all required packages (`fastapi`, `uvicorn`, `websockets`, `openai`, `pyserial`, `numpy`, `chatterbox-tts` or fallback) import cleanly without missing shared libraries. | Zero `ImportError` or `ModuleNotFoundError` messages on startup. |
| `PRE-02` | Hack Club AI Connectivity | Verify environment variable for the Hack Club AI key is loaded and test a minimal completion request against `https://ai.hackclub.com/proxy/v1`. | HTTP `200` response returned within `< 3.0 s` with valid JSON structure. |
| `PRE-03` | Chatterbox-Turbo (350M) Readiness | Verify model weights load onto GPU (CUDA) or CPU cleanly and generate a short test phrase containing `[chuckle]` and `[sigh]`. | Valid `24 kHz` mono WAV output generated with audible paralinguistic cues and no memory crash. |
| `PRE-04` | SQLite Database Initialization | Launch the server once and inspect `hugo_memory.db` schema for `users`, `care_sessions`, `sensor_logs`, and `ratings` tables. | All 4 tables exist with expected columns, primary keys, and write permissions. |
| `PRE-05` | Local Wi-Fi Network Reachability | Confirm laptop and stomach tablet are on the same subnet, client isolation is disabled on the router/hotspot, and firewall allows inbound TCP port `8000`. | Tablet browser loads the root landing page from `http://<LAPTOP_IP>:8000` in `< 1.5 s`. |
| `PRE-06` | Tablet Media Permissions | Open the tablet app over HTTPS or permitted local origin and verify browser grants access to front camera, microphone, and speaker audio output. | Camera preview stream active, mic level meter responsive, test chime plays on tablet speaker. |
| `PRE-07` | Arduino Mega 2560 USB Port & Power | Confirm USB serial port enumeration (`/dev/ttyACM0` or `COMx` at `115200` baud), verify external `5V–6V` servo PSU is active, and verify continuity between external PSU `GND` and Mega `GND`. | Mega enumerates reliably; multimeter confirms `0.0 Ω` ground continuity and `5.0V–6.0V` at servo power rail. |

---

## 4. Phase 1 Testing: Single Arduino Mega 2560, Sensors, LEDs & Robotic Arm/Hand

**Objective:** Prove that the single Arduino Mega 2560 executes all sensor reads, eye/mouth LED animations, and 6-servo arm/hand trajectories smoothly without blocking, jittering, or browning out.

### Test Case `TC-01.1`: Ultrasonic Proximity Detection (`HC-SR04`)
* **Preconditions:** Mega powered and connected to laptop serial monitor at `115200` baud; clear space (`> 150 cm`) in front of the HC-SR04 sensor.
* **Test Steps:**
  1. Observe serial output for 10 seconds with nobody in front of the sensor.
  2. Walk into range at `60 cm` (`< 80 cm` threshold) and hold position for 3 seconds.
  3. Step back beyond `120 cm`.
* **Expected Result:** No `EVT:PROXIMITY:` messages fire when clear; as soon as the subject enters `< 80 cm`, clean `EVT:PROXIMITY:<cm>` lines emit at the configured polling interval (~200 ms) with accurate distance readings (`±3 cm`), and stop once the subject steps back.
* **Common Defects to Watch For:** Erratic `0 cm` or `999 cm` spikes caused by loose `ECHO` wiring or polling too rapidly (`< 60 ms` ultrasonic echo decay). Log any jitter in `tasks.md` and enforce a minimum polling interval and median/range filter (`2 cm < dist < 80 cm`).

### Test Case `TC-01.2`: Scheduled Environment Polling (`DHT11` / `DHT22`)
* **Preconditions:** Mega connected via serial; room ambient temperature and humidity known via reference hygrometer.
* **Test Steps:**
  1. Send `POLL:ALL` over USB serial.
  2. Repeat `POLL:ALL` five times spaced 3 seconds apart.
* **Expected Result:** Mega responds within `< 50 ms` with `SENS:DIST:<cm>,TEMP:<c>,HUM:<%>` containing valid numeric values matching room conditions (`±2°C` for DHT11, `±0.5°C` for DHT22) and zero `NaN` fields.
* **Common Defects to Watch For:** Blocking `delay()` calls inside DHT libraries stalling servo interpolation. Ensure DHT reads occur at `>= 2 s` intervals and never block the main `15 ms` servo tick.

### Test Case `TC-01.3`: Head Eye LED PCB Expressions & Automatic Blinking
* **Preconditions:** Left and right eye mini LED PCBs wired to Mega Pins `9` and `10`.
* **Test Steps:**
  1. Send `STATE:IDLE` and observe for 15 seconds.
  2. Send `STATE:ATTENTIVE`, `STATE:SURFING`, `STATE:CARING`, `STATE:HAPPY`, and `STATE:ALERT` sequentially, holding each for 5 seconds.
* **Expected Result:** In `IDLE`, eyes glow at calm baseline brightness and perform a natural `~130 ms` blink every `~4.2 s`. In `SURFING`, eyes alternate smoothly in a scanning pattern. In `ALERT`, eyes pulse urgently without blinking out.
* **Common Defects to Watch For:** Blink timer overriding `ALERT` state or PWM flicker on LED PCBs lacking proper current-limiting resistors.

### Test Case `TC-01.4`: Mouth / Lip-Sync LED PCB Amplitude Mapping
* **Preconditions:** Mouth mini LED PCBs wired to Mega Pins `11` and `12`.
* **Test Steps:**
  1. Send `MOUTH:0.00` (closed).
  2. Send `MOUTH:0.25` (mid-open).
  3. Send `MOUTH:0.85` (wide-open).
  4. Stream rapid `MOUTH:` updates every `40 ms` for 5 seconds.
* **Expected Result:** At `0.00`, all mouth LEDs turn off cleanly; at `0.25`, inner mouth LEDs illuminate proportionally; at `0.85`, both inner and outer mouth LEDs illuminate brightly; rapid `40 ms` updates track smoothly with zero serial buffer drops.

### Test Case `TC-01.5`: Robotic Arm & Hand Smooth Trajectory & Power Stability
* **Preconditions:** 4 arm servos + 2 hand servos attached to Mega Pins `2–7` and powered by external `5V–6V` PSU with common `GND`.
* **Test Steps:**
  1. Send `ARM:REST` and verify neutral resting posture.
  2. Command `ARM:WAVE` $\rightarrow$ wait 2 seconds $\rightarrow$ `ARM:POINT_UI` $\rightarrow$ wait 2 seconds $\rightarrow$ `ARM:OFFER_LOLLIPOP` $\rightarrow$ wait 2 seconds $\rightarrow$ `ARM:COMFORT_REACH` $\rightarrow$ wait 2 seconds $\rightarrow$ `ARM:REST`.
  3. Rapidly interrupt mid-motion by sending `ARM:OFFER_LOLLIPOP` 400 ms after sending `ARM:WAVE`.
* **Expected Result:** Mega replies `ACK:ARM:<POSE>` immediately; servos glide smoothly at `<= 1.5°` per `15 ms` tick without violent snapping; mid-motion interruption blends smoothly from current angles to the new target; Mega never resets or drops USB serial under multi-servo load.
* **Common Defects to Watch For:** USB serial disconnect or Arduino reboot when 4+ servos move simultaneously—indicates insufficient external PSU current rating (`< 3A`) or missing decoupling capacitor across the servo power rail. Log as `CRITICAL` in `tasks.md`.

---

## 5. Phase 2 Testing: Laptop Event Bus, Priority Queue & USB Serial Bridge

**Objective:** Validate that the laptop's `asyncio.PriorityQueue` processes urgent events ahead of low-priority background work and maintains a resilient serial link to the Mega.

### Test Case `TC-02.1`: Priority Preemption (`AUDIO_DISTRESS` vs. `SCHEDULED_TICK`)
* **Preconditions:** Laptop server running with event queue active.
* **Test Steps:**
  1. Enqueue a low-priority `SCHEDULED_TICK` (`priority = 3`) and a `PROXIMITY_DETECTED` (`priority = 2`) simultaneously with an `AUDIO_DISTRESS` (`priority = 0`, `"Ow!"`).
* **Expected Result:** The worker dequeues and processes `AUDIO_DISTRESS` (`priority = 0`) first, transitioning immediately into `DISTRESS_TRIAGE` before handling lower-priority items.

### Test Case `TC-02.2`: Serial Reconnect & Graceful Degradation
* **Preconditions:** Laptop server running and connected to Mega.
* **Test Steps:**
  1. Unplug the Mega USB cable while the server is in `IDLE`.
  2. Trigger a simulated `USER_TEXT` event from the tablet.
  3. Reconnect the Mega USB cable.
* **Expected Result:** Unplugging the USB cable logs a serial warning without crashing the FastAPI server or WebSocket connection; tablet chat and AI voice continue operating; reconnecting restores serial telemetry and servo/LED commands cleanly.

---

## 6. Phase 3 Testing: Stomach Tablet Wireless Bridge, Camera, Mic, Speaker & Blue Sphere UI

**Objective:** Verify two-way wireless streaming (camera/mic $\rightarrow$ laptop, audio/UI $\rightarrow$ tablet) and confirm every visual state on the stomach tablet display.

### Test Case `TC-03.1`: Blue Breathing Sphere & State Label Synchronization
* **Preconditions:** Tablet connected to `ws://<LAPTOP_IP>:8000/ws`.
* **Test Steps:**
  1. Cycle the laptop orchestrator through `IDLE`, `LISTENING`, `THINKING`, `SURFING`, `SPEAKING`, and `LOLLIPOP_MODE`.
* **Expected Result:**
  * `IDLE`: Calm breathing blue orb + `IDLE` label.
  * `LISTENING`: Expanding pulse animation + `LISTENING` label.
  * `THINKING`: Steady cognitive pulse + `THINKING` label.
  * `SURFING`: Cyan-blue search wave ripple + `SURFING` label.
  * `SPEAKING`: Vocal energy wave + `SPEAKING` label.
  * `LOLLIPOP_MODE`: Warm glow + `LOLLIPOP CARE` label and visible lollipop comfort card.

### Test Case `TC-03.2`: Tablet Camera Frame & Microphone Audio Upstream Loop
* **Preconditions:** Tablet mounted in normal room lighting; microphone unmuted.
* **Test Steps:**
  1. Stand in front of the tablet camera and verify frame arrival rate on the laptop server (`~2 FPS` JPEG frames).
  2. Speak `"Hello Hugo"` and `"Ow!"` into the tablet microphone.
* **Expected Result:** Laptop receives valid non-empty base64 camera frames and clean speech transcripts; `"Ow!"` immediately classifies as `AUDIO_DISTRESS`.

### Test Case `TC-03.3`: Tablet Speaker Playback & Acoustic Echo Isolation
* **Preconditions:** Tablet volume set to `75%`; tablet mic active.
* **Test Steps:**
  1. Trigger a long spoken response from Hugo containing the word `"Ow"` or `"satisfied"` in his own reply.
* **Expected Result:** Audio plays clearly through the **tablet speaker** with `< 350 ms` start latency after synthesis; Hugo's microphone input is gated or echo-suppressed while `state == SPEAKING` so Hugo **never** triggers himself.
* **Common Defects to Watch For:** Self-triggering loop where tablet mic picks up tablet speaker output and re-submits Hugo's own words as a new `USER_TEXT` event. Log in `tasks.md` and enforce a `bot_speaking` mute/cooldown window (`+250 ms` after playback finishes).

---

## 7. Phase 4 Testing: Person Recognition, New-User Onboarding & SQLite Memory

**Objective:** Confirm that Hugo accurately distinguishes unknown visitors from returning saved users and persists profiles across server restarts.

### Test Case `TC-04.1`: Unknown Visitor Onboarding Flow (`"Hello. I am Hugo. Who are you?"`)
* **Preconditions:** Empty `users` table in `hugo_memory.db`; system in `IDLE`.
* **Test Steps:**
  1. Step within `< 80 cm` of the ultrasonic sensor (or send initial speech).
  2. Observe tablet UI, Arduino Mega arm/eyes, and tablet speaker output.
  3. Reply with your name (e.g., `"My name is Aarav"`).
* **Expected Result:**
  1. System enters `ONBOARDING`, Arduino executes `ARM:WAVE` and `STATE:ATTENTIVE`, and tablet speaker plays `"Hello. I am Hugo. Who are you?"` with synced mouth LEDs.
  2. After replying `"My name is Aarav"`, server extracts `"Aarav"`, inserts a new profile row into SQLite `users`, opens a `care_sessions` record, greets `"Hello, Aarav..."`, and updates the tablet header pill to `User: Aarav`.

### Test Case `TC-04.2`: Returning User Recognition & Context Recall
* **Preconditions:** `"Aarav"` profile saved from `TC-04.1`; previous session closed cleanly; server restarted to prove disk persistence.
* **Test Steps:**
  1. Approach Hugo again as `"Aarav"`.
* **Expected Result:** Hugo recognizes `"Aarav"` without repeating `"Who are you?"`, loads saved baseline metrics and past session history, and greets him by name.

---

## 8. Phase 5 Testing: Scheduled Sensor Polling & Baseline Anomaly Alerts

**Objective:** Validate background scheduled sensor ticks, silent logging during normal readings, and proactive check-ins when values drift outside personal baselines.

### Test Case `TC-05.1`: Normal Scheduled Tick (Non-Intrusive Background Logging)
* **Preconditions:** Active session or `IDLE` state; ambient room temp within saved baseline (`16°C–32°C`).
* **Test Steps:**
  1. Allow two consecutive scheduled sensor timer intervals to fire.
* **Expected Result:** Laptop polls `POLL:ALL` on Mega, inserts two new timestamped rows into SQLite `sensor_logs`, refreshes the tablet sensor pill (`Dist` / `Temp`), and does **not** interrupt ongoing conversation with unnecessary alarms.

### Test Case `TC-05.2`: Out-of-Baseline Sensor Anomaly Check-In
* **Preconditions:** Saved baseline temp `24.0°C`; simulated or real reading spikes to `36.5°C`.
* **Test Steps:**
  1. Trigger a scheduled sensor tick receiving `TEMP:36.5`.
* **Expected Result:** Anomaly rule detects breach against saved baseline, queues a proactive check-in event, transitions to `SPEAKING` with caring eyes, and asks the user if they are feeling warm or uncomfortable.

---

## 9. Phase 6 Testing: Hack Club AI Reasoning, Web Surfing (`SURFING`) & Lollipop Comfort Mode

**Objective:** Verify structured JSON compliance from `https://ai.hackclub.com/proxy/v1`, live web search visualization (`SURFING`), and lollipop comfort/reward behavior.

### Test Case `TC-06.1`: Standard Conversational Reasoning (`THINKING`)
* **Preconditions:** Active user session.
* **Test Steps:**
  1. Ask: `"I have a mild headache after studying for three hours. What should I do?"`
* **Expected Result:** Tablet displays `THINKING` on the blue sphere while querying `https://ai.hackclub.com/proxy/v1`; AI returns valid JSON with calm care advice, populates `results_summary` and `training_or_care_steps` cards on the tablet, and speaks concise reassuring steps.

### Test Case `TC-06.2`: Live Information Lookup (`SURFING`)
* **Preconditions:** Active user session with internet access on laptop.
* **Test Steps:**
  1. Ask: `"Search for simple 2-minute box breathing exercises and explain how to do them."`
* **Expected Result:** Tablet immediately switches blue sphere animation and status word to `SURFING`; Arduino switches eyes to `SURFING` and points toward the tablet (`ARM:POINT_UI`); once retrieved, tablet displays the summarized steps in the results/training cards and Hugo speaks them clearly.

### Test Case `TC-06.3`: Lollipop Comfort & Reward Mode (Replacing Hug Mode)
* **Preconditions:** Active user session.
* **Test Steps:**
  1. Say: `"I feel really stressed and sad today, can I get a hug?"`
* **Expected Result:** Because physical hug hardware is absent, Hugo sets `offer_lollipop = true` and `ui_status = LOLLIPOP_MODE`, warmly explains that he cannot give a physical hug and offers a lollipop instead (with `[chuckle]`), displays the **Lollipop Comfort Mode** card on the tablet, and moves the robotic arm/hand to `ARM:OFFER_LOLLIPOP`.

---

## 10. Phase 7 Testing: Chatterbox-Turbo (350M) Voice Synthesis & Lip-Sync Alignment

**Objective:** Verify expressive paralinguistic delivery (`[chuckle]`, `[sigh]`) and tight visual synchronization between tablet speaker audio and Arduino mouth LEDs.

### Test Case `TC-07.1`: Paralinguistic Tag Rendering
* **Preconditions:** Chatterbox-Turbo (350M) loaded on laptop.
* **Test Steps:**
  1. Synthesize lines containing `[chuckle]` and `[sigh]`.
* **Expected Result:** Chatterbox-Turbo renders natural non-verbal chuckles/sighs inline without reading the literal bracketed words `"chuckle"` or `"sigh"` aloud.
* **Common Defects to Watch For:** Unsupported tags causing literal pronunciation or audio artifacts. Restrict prompts strictly to verified Chatterbox-Turbo tags (`[chuckle]`, `[sigh]`, `[laugh]`, `[gasp]`).

### Test Case `TC-07.2`: Audio-to-Mouth LED Lip-Sync Drift Check
* **Preconditions:** Tablet speaker and Arduino mouth LEDs both visible side-by-side.
* **Test Steps:**
  1. Play a 10-second multi-sentence response from Hugo and record a 60 FPS smartphone video of both the tablet screen and Arduino mouth LEDs.
* **Expected Result:** Mouth LEDs open on voiced syllables, close during inter-sentence pauses, remain within `±80 ms` of the audible speech on the tablet speaker, and return cleanly to `MOUTH:0.00` (all mouth LEDs off) within `50 ms` of audio completion.

---

## 11. Phase 8 Testing: Ratings Capture, Session Persistence & Mandatory Exit Gate

**Objective:** Verify that user pain/satisfaction ratings save to SQLite and that Hugo strictly enforces the `"I am satisfied with my care"` completion rule.

### Test Case `TC-08.1`: Pain / Mood Rating Capture (`1–10`)
* **Preconditions:** Active user session with rating buttons visible on the stomach tablet.
* **Test Steps:**
  1. Tap rating `4` on the tablet screen (and test high rating `8` in a separate run).
* **Expected Result:** SQLite `ratings` table logs `score = 4` linked to `session_id` and `user_id`; tapping `8` or higher automatically escalates the active session into `DISTRESS_TRIAGE` and triggers a supportive follow-up check.

### Test Case `TC-08.2`: Premature Exit Rejection vs. Mandatory Exit Phrase Confirmation
* **Preconditions:** Active session open.
* **Test Steps:**
  1. Say `"Bye Hugo"` or `"Go to sleep"` without saying the required phrase.
  2. Next, say or tap `"I am satisfied with my care"`.
* **Expected Result:**
  1. On `"Bye Hugo"`, Hugo politely stays active and reminds the user that he cannot deactivate until they say `"I am satisfied with my care"`.
  2. On `"I am satisfied with my care"`, Hugo speaks a warm farewell, updates `care_sessions.satisfied = 1` and `ended_at` in SQLite, returns arm/hand to `ARM:REST`, sets eyes to `IDLE`, and resets the tablet UI to `IDLE`.

---

## 12. Phase 9 Testing: Full End-to-End Integration, Stress & Chaos Scenarios

Run all five end-to-end scenarios back-to-back without restarting the server or Arduino Mega:

1. **`E2E-01` Complete New-User Journey:** Approach (`HC-SR04`) $\rightarrow$ `"Who are you?"` $\rightarrow$ Name registration $\rightarrow$ `"Ow!"` distress triage $\rightarrow$ `1–10` rating $\rightarrow$ Lollipop comfort offer (`ARM:OFFER_LOLLIPOP`) $\rightarrow$ `"I am satisfied with my care"` $\rightarrow$ `IDLE`.
2. **`E2E-02` Returning-User Web Surfing Journey:** Approach $\rightarrow$ Greeted by saved name $\rightarrow$ Ask external question (`SURFING` orb + `ARM:POINT_UI`) $\rightarrow$ Results & training cards displayed $\rightarrow$ Satisfaction rating $\rightarrow$ Exit confirmation.
3. **`E2E-03` Multi-Turn Rapid Interruption Stress Test:** Submit a new speech message while Hugo is in `THINKING` or `SPEAKING` and confirm clean cancellation/queuing without overlapping audio streams or stuck tablet labels.
4. **`E2E-04` Wi-Fi Drop & Reconnect Resilience:** Toggle tablet Wi-Fi off for 10 seconds mid-session and turn it back on; confirm tablet WebSocket auto-reconnects and re-hydrates current state and user profile from the laptop.
5. **`E2E-05` 30-Minute Continuous Soak Test:** Leave the entire system running for 30 minutes with scheduled sensor ticks firing every 30 seconds and periodic interactions; verify zero memory growth, zero SQLite lock errors, zero servo overheating, and stable serial communication.

---

## 13. Comprehensive Failure-Mode Diagnosis & Root-Cause Resolution Playbook

When a test fails, locate its symptom in the table below, log a ticket in `tasks.md`, and apply the prescribed corrective fix:

| Failure Symptom | Likely Root Cause (`RC-*`) | Diagnostic Check | Exact Corrective Fix |
| :--- | :--- | :--- | :--- |
| Arduino Mega resets or disconnects USB whenever arm moves | `RC-HW-PWR`: Servos drawing peak stall current from Mega `5V` pin or missing common `GND` | Measure `5V` rail voltage during `ARM:WAVE` | Move all 6 servo `V+` leads to dedicated external `5V–6V` (`>= 3A`) PSU, add a `1000 µF` electrolytic capacitor across PSU rails, and verify solid common `GND` to Mega. |
| Servo twitches or snaps violently on boot | `RC-HW-PWR` / `RC-SER-PROTO`: Uninitialized target angles or zero-step jump | Inspect initial `currentAngles` vs physical horn alignment | Calibrate mechanical horn centers at `90°`, initialize `currentAngles` to safe resting angles before `attach()`, and enforce `<= 1.5°` interpolation per `15 ms`. |
| Mouth LEDs lag behind tablet voice by `> 200 ms` | `RC-NET-WS` / `RC-AI-TTS`: Audio playback starts late on tablet while laptop already finished sending `MOUTH:` loop | Compare timestamp of `PLAY_SPEECH` receipt on tablet vs `MOUTH:` serial timestamps | Synchronize start using a small pre-buffer delay (`~120 ms`) or drive lip-sync ticks from tablet playback progress events. |
| Hugo triggers himself while speaking | `RC-FSM-RACE`: Tablet microphone captures speaker output during `SPEAKING` | Check `USER_TEXT` arrival timestamps against `SPEAKING` duration | Mute or discard incoming STT transcripts while `state == SPEAKING` plus a `300 ms` tail guard window. |
| Tablet UI freezes on `THINKING` or `SURFING` | `RC-AI-TTS`: Hack Club AI timeout, network hiccup, or non-JSON text response | Check laptop server exception trace on `ai.hackclub.com` call | Wrap AI calls in a `12 s` timeout with automatic retry and structured fallback JSON so the state machine always transitions to `SPEAKING` and back to `LISTENING`. |
| Chatterbox-Turbo reads `[chuckle]` literally as text | `RC-AI-TTS`: Unsupported tag name or malformed bracket spacing | Inspect raw `spoken_text` string sent to TTS | Sanitize `spoken_text` via allowlist regex keeping only `[chuckle]`, `[sigh]`, `[laugh]`, and `[gasp]` surrounded by clean spaces. |
| Ultrasonic sensor triggers false `PROXIMITY_DETECTED` in empty room | `RC-HW-PWR` / `RC-SER-PROTO`: Acoustic reflection or floating `ECHO` pin | Log raw `readUltrasonicCm()` values over 60 seconds | Require 3 consecutive readings within `5 cm < dist < 80 cm` (debounce filter) before emitting `EVT:PROXIMITY:`. |
| Duplicate user profiles created for same person | `RC-ID-DB`: Face recognition threshold too strict or case-sensitive name lookup | Query `SELECT * FROM users` in `hugo_memory.db` | Normalize names (`TRIM` + case-insensitive match), store multiple face embeddings per `user_id`, and allow verbal confirmation (`"Welcome back, Aarav?"`). |
| Tablet camera stream causes high CPU / Wi-Fi lag | `RC-NET-WS`: Uncompressed full-resolution frames sent too fast | Inspect WebSocket frame byte size and interval | Downscale frames on tablet to `320x240` JPEG at `0.5–0.6` quality and cap transmission at `1–2 FPS` (or pause streaming once user is identified). |

---

## 14. Release Sign-Off Criteria & Production Readiness Gate

The Hugo companion system is approved for live demonstration and daily operation **only when all six gates below pass**:

1. **Zero Open `CRITICAL` or `HIGH` Tickets in `tasks.md`:** Every defect discovered during Phases 1–9 has a documented root cause, corrective fix, and 3/3 regression pass entry under `## Resolved & Verified Tasks`.
2. **Hardware Safety & Power Stability Verified:** 30-minute soak test (`E2E-05`) completes with zero Mega brownouts, zero servo overheating, and smooth motion across all 5 arm/hand poses (`REST`, `WAVE`, `POINT_UI`, `OFFER_LOLLIPOP`, `COMFORT_REACH`).
3. **Stomach Tablet Visual & Media Integrity:** Blue breathing sphere, all 6 status words, results/training cards, lollipop comfort card, `1–10` ratings, camera/mic uplink, and speaker downlink run smoothly without echo loops.
4. **Identity & Scheduled Telemetry Accuracy:** New users onboard cleanly via `"Hello. I am Hugo. Who are you?"`, returning users are recognized automatically, and scheduled sensor ticks log to SQLite without disrupting active conversations.
5. **AI & Voice Quality:** Hack Club AI (`https://ai.hackclub.com/proxy/v1`) handles both reasoning (`THINKING`) and live web search (`SURFING`) reliably, and Chatterbox-Turbo (350M) delivers warm, lip-synced speech with natural paralinguistic cues.
6. **Mandatory Exit Gate Enforcement:** No care session ever terminates prematurely; every session closes cleanly upon confirming `"I am satisfied with my care"`.