# Hugo Software QA & Defect Tracking (`tasks.md`)

Tracked per [test.md](file:///d:/Default%20Project/Hugo_v2/test.md) Section 2 (Software-Only QA Scope; physical Arduino Mega hardware excluded).

## Open Defects

_None._

---

## Resolved & Verified Tasks

### `TASK-007`: Nearby Doctor Search and Provider Links
* **Severity:** `MEDIUM`
* **Subsystem:** `WEB_SEARCH`
* **Symptom Description:** Requests for nearby doctors were not recognized as live-search requests, and Hugo could not provide provider pages.
* **Root-Cause Category & Diagnosis:** `RC-SEARCH-INTENT` — doctor and clinic queries were absent from live-search intent detection, and the search response discarded source URLs.
* **Corrective Action Taken:** Route provider searches through web search, request browser location permission for “near me” queries, ask for a city or postal code if location is unavailable, and display cited provider pages plus a Google Maps results link. The feature does not book appointments or contact providers.
* **Regression Verification:** Added tests for doctor-search routing, optional location, source citations, and provider link creation.

### `TASK-004`: Delayed, Repeated, or Interrupted TTS Replies
* **Severity:** `HIGH`
* **Subsystem:** `TTS_PIPELINE`
* **Symptom Description:** Hugo waited for every sentence to synthesize and for hardware lip-sync to finish before completing speech handling. Browser autoplay rejection also discarded the current sentence, and delayed chunks could arrive after an interruption.
* **Root-Cause Category & Diagnosis:** `RC-TTS-ORDER` — sentence WAVs were concatenated before delivery, speech synthesis and lip-sync shared the event path, and the tablet advanced its queue when audio playback was blocked.
* **Corrective Action Taken:** Send each synthesized sentence immediately with an ordered index and shared speech ID; run synthesis and lip-sync as cancellable background tasks; reject stale chunks; retry blocked audio on a user gesture.
* **Regression Verification:** Added `tests/test_speech_pipeline.py` to verify one ordered speech stream and one initial playback message. Passed with the available mock TTS engine.

### `TASK-005`: Repeated Hugo Introduction After Onboarding
* **Severity:** `MEDIUM`
* **Subsystem:** `CONVERSATION`
* **Symptom Description:** After Hugo asked who the user was, onboarding prompted the model to introduce itself again, with no greeting in conversation history.
* **Root-Cause Category & Diagnosis:** `RC-GREETING-HISTORY` — the onboarding follow-up requested another introduction and omitted the initial greeting from history.
* **Corrective Action Taken:** Store the initial greeting in conversation history and ask the model to acknowledge the user's name without repeating Hugo's introduction.
* **Regression Verification:** Added onboarding and normal conversation assertions to `tests/test_state.py`.

### `TASK-006`: Unrequested Medical Check-ins and Duplicate Spoken Replies
* **Severity:** `HIGH`
* **Subsystem:** `CARE_ROUTING`
* **Symptom Description:** Background sensor anomalies initiated spoken medical triage; comfort requests exposed rating UI; ECG and breathing shortcuts emitted duplicate or unsupported check-in speech.
* **Root-Cause Category & Diagnosis:** `RC-TRIAGE-ROUTING` — sensor thresholds and comfort keywords were allowed to open rating flows, and shortcut handlers sent speech before invoking the shared TTS path.
* **Corrective Action Taken:** Keep sensor anomalies in silent telemetry, reserve rating triage for user distress or high pain, remove duplicate shortcut broadcasts, and route breathing requests through the normal response path.
* **Regression Verification:** Added explicit distress, ordinary conversation, comfort, and silent sensor anomaly cases to `tests/test_state.py`.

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
