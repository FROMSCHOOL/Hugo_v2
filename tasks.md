# Hugo Software QA & Defect Tracking (`tasks.md`)

Tracked per [test.md](file:///d:/Default%20Project/Hugo_v2/test.md) Section 2 (Software-Only QA Scope; physical Arduino Mega hardware excluded).

## Open Defects

_None._

---

## Resolved & Verified Tasks

### `TASK-001`: `SCHEDULED_TICK` Not Preempted by `PROXIMITY_DETECTED`
* **Severity:** `HIGH`
* **Subsystem:** `LAPTOP_BUS`
* **Test Case ID Where Found:** `TC-02.1`
* **Symptom Description:** When `SCHEDULED_TICK`, `PROXIMITY_DETECTED`, and `AUDIO_DISTRESS` were enqueued together, `AUDIO_DISTRESS` ran first, but `SCHEDULED_TICK` dequeued ahead of `PROXIMITY_DETECTED` (`['AUDIO_DISTRESS', 'SCHEDULED_TICK', 'PROXIMITY_DETECTED']`).
* **Reproduction Steps:**
  1. Enqueue `SCHEDULED_TICK`, `PROXIMITY_DETECTED`, and `AUDIO_DISTRESS` onto `AsyncEventBus`.
  2. Call `dispatch_once()` three times.
* **Observed Telemetry / Logs:** `[FAIL] TC-02.1: order=['AUDIO_DISTRESS', 'SCHEDULED_TICK', 'PROXIMITY_DETECTED']`
* **Root-Cause Category & Diagnosis:** `RC-FSM-RACE` — In `hugo/events/models.py`, `_DEFAULT_PRIORITY_MAP` assigned `EventPriority.NORMAL` (`2`) to both `PROXIMITY_DETECTED` and `SCHEDULED_TICK`, so FIFO timestamp ordering let `SCHEDULED_TICK` run before `PROXIMITY_DETECTED`.
* **Corrective Action Taken:** Changed `EventType.SCHEDULED_TICK` priority in `hugo/events/models.py` to `EventPriority.LOW` (`3`), ensuring `AUDIO_DISTRESS` (`0`) > `USER_SPEECH`/`TABLET_INPUT` (`1`) > `PROXIMITY_DETECTED` (`2`) > `SCHEDULED_TICK`/`CAMERA_FRAME` (`3`).
* **Regression Verification:** `RESOLVED` — Verified 3/3 passes in `qa_phases.py` (`TC-02.1`) and `tests/test_events.py`.

### `TASK-002`: Missing Post-Speech Echo-Isolation Cooldown in Tablet Mic Listener
* **Severity:** `MEDIUM`
* **Subsystem:** `TABLET_APP`
* **Test Case ID Where Found:** `TC-03.3`
* **Symptom Description:** `resumeRecognitionAfterSpeech()` in `tablet/media.js` cleared `isSpeaking = false` immediately on audio `ended`, leaving no tail guard window against speaker echo.
* **Reproduction Steps:**
  1. Play Hugo WAV audio on tablet speaker while Web Speech API listening is enabled.
  2. Observe recognition restart timing immediately on `ended`.
* **Observed Telemetry / Logs:** Code inspection of `tablet/media.js` showed immediate `isSpeaking = false` without the `+250 ms` tail guard specified in `test.md` `TC-03.3`.
* **Root-Cause Category & Diagnosis:** `RC-FSM-RACE` — Immediate mic resume after playback completion.
* **Corrective Action Taken:** Wrapped `resumeRecognitionAfterSpeech()` in `tablet/media.js` with a `280 ms` `setTimeout` cooldown before setting `isSpeaking = false` and restarting recognition.
* **Regression Verification:** `RESOLVED` — Verified in `tablet/media.js` and E2E tablet static serving checks.

### `TASK-003`: Returning User Saying `"it is <Name>"` Not Recognized
* **Severity:** `MEDIUM`
* **Subsystem:** `IDENTITY_DB`
* **Test Case ID Where Found:** `TC-04.2`
* **Symptom Description:** When a returning user (`Aarav`) said `"Hi Hugo, it is Aarav"`, `extract_name_from_speech` returned `None`, causing Hugo to re-enter `ONBOARDING` instead of greeting `Aarav`.
* **Reproduction Steps:**
  1. Onboard `Aarav` and close the session with `"I am satisfied with my care"`.
  2. Send `"Hi Hugo, it is Aarav"`.
* **Observed Telemetry / Logs:** `[FAIL] TC-04.2 Returning user recognized` (`post_ui_status == "ONBOARDING"`).
* **Root-Cause Category & Diagnosis:** `RC-ID-DB` — `_NAME_PATTERNS` in `hugo/identity/recognizer.py` matched `it's|its` but omitted `it is`.
* **Corrective Action Taken:** Added `it is` to `_NAME_PATTERNS` in `hugo/identity/recognizer.py`.
* **Regression Verification:** `RESOLVED` — Re-tested `TC-04.2` and `tests/test_db.py`.
