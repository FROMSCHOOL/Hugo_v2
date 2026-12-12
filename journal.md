# Hugo Companion Engineering Journal (`journal.md`)

**Date:** 2026-12-10  
**Project:** Hugo Personal Care Companion (`d:\Default Project\Hugo_v2`)  
**Scope:** Environment/skills setup, backend & AI upgrades, stomach tablet UI rebuild, and software-only QA verification per `hugo_detail.md` and `test.md`.

---

## 1. Environment & `.agents/skills` Setup
- Installed **Node.js LTS (`26.15.0`)** via `winget` (`OpenJS.NodeJS.LTS`) so `npx @rmyndharis/antigravity-skills` could run.
- Installed **11 project skills** into `.agents/skills/` using `AG_SKILLS_DIR=.agents/skills`:
  - **Architecture, UI & Debugging:** `ui-ux-designer`, `ui-visual-validator`, `frontend-developer`, `fastapi-pro`, `python-pro`, `debugger`, `ai-engineer`.
  - **Testing & QA:** `python-testing-patterns`, `e2e-testing-patterns`, `test-automator`, `unit-testing-test-generate`.

---

## 2. Backend, AI, Identity & Serial Upgrades
- **`hugo/ai/client.py`:**
  - Added `arm_gesture` (`REST`, `WAVE`, `POINT_UI`, `OFFER_LOLLIPOP`, `COMFORT_REACH`) to `HUGO_SYSTEM_PROMPT`, `AIResponse`, and `parse_ai_response()`.
- **`hugo/identity/recognizer.py`:**
  - Updated `extract_name_from_speech()` to ignore common non-name words (`"hi"`, `"hello"`, `"hey"`, `"hugo"`, `"help"`, `"ow"`, etc.) so greetings are never saved as user names.
  - Added `"it is"`, `"it's"`, and `"its"` to `_NAME_PATTERNS` for returning-user recognition.
- **`hugo/serial_bridge/bridge.py`:**
  - Extended `_SENS_RE` and `parse_arduino_line()` to support both `SENS:TEMP:<c>,HUM:<%>` and `SENS:DIST:<cm>,TEMP:<c>,HUM:<%>`.
  - Added `ArduinoSerialBridge.send_poll_all()` (`POLL:ALL\n`).
- **`hugo/events/models.py`:**
  - Updated `_DEFAULT_PRIORITY_MAP` so `EventType.SCHEDULED_TICK` has `EventPriority.LOW` (`3`), ensuring `PROXIMITY_DETECTED` (`2`) preempts background sensor ticks.
- **`hugo/state/machine.py`:**
  - Added `select_person_id` handling in `CareStateMachine.handle_event()` for one-click profile switching from the tablet UI.
  - Added polite re-prompting during `ONBOARDING` when an utterance does not contain a valid name.
  - Enabled automatic name inference from first-turn utterances (`extract_name_from_speech`) when `active_user` is `None`.
- **`hugo/server/orchestrator.py` & `hugo/server/app.py`:**
  - Added `HugoOrchestrator.get_telemetry_snapshot()` and pushed live `telemetry` updates (`distance_cm`, `temp_c`, `humidity_pct`, `arm_pose`, `arduino_mock`) on WebSocket connect, `silent_log`, and `speak`.
  - Updated `_run_ai_pipeline()` to honor `ai_resp.arm_gesture` and use context-aware fallback responses if the AI call fails.
  - Added `GET /api/status` returning current UI state, care mode, active user, telemetry, and saved users.

---

## 3. Stomach Tablet UI Rebuild
- **`tablet/index.html` & `tablet/styles.css`:**
  - Added a live telemetry header pill (`Dist`, `Temp`, `Hum`), profile switcher dropdown (`#user-select`), audio unlock/mute button (`#btn-audio-unlock`), autoplay-blocked banner (`#audio-banner`), quick-care chips (`#quick-chips`), and a scrollable conversation log (`#chat-log`).
  - Applied progressive disclosure so onboarding, lollipop comfort, guided training steps, ratings, and the `"I am satisfied with my care"` exit gate appear only when relevant.
- **`tablet/orb.js`:**
  - Upgraded `#orb-canvas` to `devicePixelRatio`-aware rendering with smoothed vocal amplitude interpolation, rotating cognitive arcs (`THINKING`/`SURFING`), and vocal-reactive bars (`SPEAKING`).
- **`tablet/media.js` & `tablet/app.js`:**
  - Removed the false mic-peak (`> 0.88`) distress trigger.
  - Added `AudioContext` unlock on user gesture, autoplay-blocked detection, exponential WebSocket reconnect backoff, and a `280 ms` post-speech echo-isolation cooldown in `resumeRecognitionAfterSpeech()`.
  - Mapped `LOLLIPOP_MODE` -> `LOLLIPOP CARE` and `ALERT_CHECK` -> `CARE TRIAGE` display badges.

---

## 4. Software-Only QA & Defect Tracking (`tasks.md`)
Created `tasks.md` and executed software-only checks from `test.md` (physical Arduino hardware excluded):
- **Defects Logged & Resolved in `tasks.md`:**
  - `TASK-001` (`TC-02.1`, `HIGH`): Fixed `SCHEDULED_TICK` priority in `hugo/events/models.py`.
  - `TASK-002` (`TC-03.3`, `MEDIUM`): Added `280 ms` post-speech mic cooldown in `tablet/media.js`.
  - `TASK-003` (`TC-04.2`, `MEDIUM`): Added `"it is"` to `_NAME_PATTERNS` in `hugo/identity/recognizer.py`.
- **Verification Results:**
  - `PRE-01` (Python imports & CUDA check): **PASS** (`torch 2.6.0+cu124`, `cuda: True`).
  - `PRE-02` (Hack Club AI live completion): **PASS** (`3.61s`).
  - `PRE-03` (Chatterbox-Turbo 350M via `scripts/tts_preview.py`): **TIMEOUT (>60s)** on cold start; mock TTS + `extract_lipsync_frames` (`TC-07.2`) **PASS** (`24000 Hz`, `85` frames).
  - `PRE-04` (SQLite schema): **PASS** (`users`, `sessions`, `sensor_logs`).
  - `TC-02.1` & `TC-02.2` (Event priority & serial fallback): **PASS**.
  - `TC-03.1` (Tablet HTTP, static assets & WebSocket): **PASS**.
  - `TC-04.1` & `TC-04.2` (Onboarding & returning user `"Aarav"`): **PASS**.
  - `TC-05.2` (Out-of-baseline anomaly `temp_c=36.5`): **PASS**.
  - `TC-06.2` & `TC-06.3` (`WebSurfer` `2.85s` + `SURFING`, `LOLLIPOP_MODE`): **PASS**.
  - `TC-08.1` & `TC-08.2` (High-pain escalation, `"Bye Hugo"` rejection, `"I am satisfied with my care"` exit gate): **PASS**.
  - Unit tests (`..\.venv-chatterbox\Scripts\python.exe -m unittest discover -s tests -v`): **18/18 PASS** (`0.069s`).
