r"""Four simulated end-to-end dry runs for the Hugo central brain spine.

Run:
    ..\.venv-chatterbox\Scripts\python.exe -m simulators.dry_runs
"""

from __future__ import annotations

import asyncio

from bus.events import PriorityBus, SpineEventType
from bus.state_machine import HugoSpine, SpineState
from config.settings import load_spine_config
from memory.database import MemoryStore
from simulators.events import (
    sim_dht_reading,
    sim_distress_ow,
    sim_lollipop_request,
    sim_proximity,
    sim_rating,
    sim_satisfied_exit,
    sim_utterance,
)


async def run_all_dry_runs() -> None:
    cfg = load_spine_config()
    memory = MemoryStore(":memory:")
    spine = HugoSpine(cfg, memory)
    bus = PriorityBus()

    try:
        # Scenario 1: New person arrives -> onboarding -> saved to SQLite -> satisfied exit -> IDLE
        r1 = spine.handle_event(sim_proximity(52.0))
        assert r1.state == SpineState.ONBOARDING and "Who are you?" in r1.spoken_text
        r2 = spine.handle_event(sim_utterance("My name is Hiro", face_embedding=[0.9, 0.1, 0.0]))
        assert r2.active_user == "Hiro"
        assert memory.lookup_user(name="Hiro") is not None
        r3 = spine.handle_event(sim_satisfied_exit())
        assert r3.session_closed and r3.state == SpineState.IDLE
        print("[PASS] Dry Run 1: New person onboarding -> SQLite save -> satisfied exit -> IDLE")

        # Scenario 2: Known person returns -> profile loaded -> lollipop comfort -> rating saved
        r4 = spine.handle_event(sim_proximity(48.0, face_embedding=[0.89, 0.12, 0.0]))
        assert r4.active_user == "Hiro" and "Welcome back, Hiro" in r4.spoken_text
        r5 = spine.handle_event(sim_lollipop_request())
        assert r5.state == SpineState.LOLLIPOP_MODE and r5.lollipop_offered
        r6 = spine.handle_event(sim_rating(pain_rating=3, satisfaction_rating=5))
        assert r6.state == SpineState.RESULTS_RATING
        r7 = spine.handle_event(sim_satisfied_exit())
        assert r7.session_closed
        sessions = memory.get_user_sessions(memory.lookup_user(name="Hiro").id)
        assert sessions[0].lollipop_offered and sessions[0].pain_rating == 3 and sessions[0].satisfaction_rating == 5
        print("[PASS] Dry Run 2: Returning user -> lollipop comfort -> rating persisted")

        # Scenario 3: Scheduled sensor tick -> normal logs quietly; out-of-range triggers alert
        r8 = spine.handle_event(sim_dht_reading(temp_c=23.5, humidity_pct=50.0))
        assert r8.state == SpineState.IDLE and not r8.alert_triggered
        r9 = spine.handle_event(sim_dht_reading(temp_c=35.5, humidity_pct=50.0))
        assert r9.alert_triggered and "Sensor alert" in r9.spoken_text
        logs = memory.get_sensor_logs(limit=4)
        assert len(logs) == 4 and any(l.is_anomaly for l in logs)
        print("[PASS] Dry Run 3: Normal sensor tick quiet; out-of-range reading triggers alert")

        # Scenario 4: "Ow!" fires mid-check -> preempts SENSOR_TICK & jumps straight to triage
        spine.handle_event(sim_proximity(45.0, face_embedding=[0.9, 0.1, 0.0]))
        await bus.publish(sim_dht_reading(temp_c=24.0, humidity_pct=50.0))
        await bus.publish(sim_distress_ow("Ow!"))
        first = await bus.get_next()
        assert first.event_type == SpineEventType.DISTRESS_OW
        r10 = spine.handle_event(first)
        assert r10.state == SpineState.LOLLIPOP_MODE and r10.lollipop_offered and spine.triage_active
        print("[PASS] Dry Run 4: 'Ow!' preempts background tick -> immediate triage/care")
    finally:
        memory.close()


if __name__ == "__main__":
    asyncio.run(run_all_dry_runs())
