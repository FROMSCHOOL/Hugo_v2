"""Unit tests for the Hugo care state machine and decision tree."""

import unittest

from hugo.db import ProfileStore
from hugo.events import EventType, normalize_event
from hugo.identity import ONBOARDING_PROMPT, IdentityService
from hugo.state import CareMode, CareStateMachine, UIState
from hugo.state.machine import detect_doctor_search_intent


class TestCareStateMachine(unittest.TestCase):
    def setUp(self) -> None:
        self.store = ProfileStore(":memory:")
        self.identity = IdentityService(self.store)
        self.sm = CareStateMachine(self.identity, high_pain_threshold=7)

    def tearDown(self) -> None:
        self.store.close()

    def test_scheduled_tick_normal_does_not_interrupt(self) -> None:
        ev = normalize_event(
            EventType.SCHEDULED_TICK,
            "scheduler",
            {"readings": {"temp_c": 22.5, "humidity_pct": 45.0, "heart_rate_bpm": 72.0}},
        )
        decision = self.sm.handle_event(ev)
        self.assertEqual(decision.action, "silent_log")
        self.assertEqual(decision.ui_state, UIState.IDLE)

    def test_scheduled_tick_anomaly_does_not_start_medical_check(self) -> None:
        ev = normalize_event(
            EventType.SCHEDULED_TICK,
            "scheduler",
            {"readings": {"temp_c": 35.0, "heart_rate_bpm": 132.0}},
        )
        decision = self.sm.handle_event(ev)
        self.assertEqual(decision.action, "silent_log")
        self.assertEqual(decision.ui_state, UIState.IDLE)
        self.assertEqual(self.sm.context.care_mode, CareMode.NONE)

    def test_explicit_not_okay_starts_triage(self) -> None:
        self.store.create_user("Hiro")
        decision = self.sm.handle_event(normalize_event(
            EventType.USER_SPEECH, "mic", {"name": "Hiro", "text": "I am not okay"}
        ))
        self.assertEqual(decision.action, "ai_reason")
        self.assertTrue(decision.show_rating)
        self.assertEqual(self.sm.context.care_mode, CareMode.TRIAGE_AND_COMFORT)

    def test_ordinary_chat_does_not_start_triage_or_repeat_greeting(self) -> None:
        self.store.create_user("Hiro")
        decision = self.sm.handle_event(normalize_event(
            EventType.USER_SPEECH, "mic", {"name": "Hiro", "text": "What time is it?"}
        ))
        self.assertEqual(decision.action, "ai_reason")
        self.assertEqual(self.sm.context.care_mode, CareMode.CONVERSATION)

    def test_unknown_user_routes_to_onboarding(self) -> None:
        ev = normalize_event(EventType.PROXIMITY_DETECTED, "arduino", {"distance_cm": 50.0})
        decision = self.sm.handle_event(ev)
        self.assertEqual(decision.action, "onboard_prompt")
        self.assertEqual(decision.ui_state, UIState.ONBOARDING)
        self.assertEqual(decision.spoken_override, ONBOARDING_PROMPT)

        # Complete onboarding with name
        name_ev = normalize_event(EventType.USER_SPEECH, "mic", {"text": "My name is Hiro"})
        follow = self.sm.handle_event(name_ev)
        self.assertEqual(follow.action, "ai_reason")
        self.assertIsNotNone(self.sm.context.active_user)
        self.assertEqual(self.sm.context.active_user.name, "Hiro")
        self.assertNotIn("introduce yourself", follow.prompt_text.lower())

    def test_comfort_request_does_not_open_medical_rating(self) -> None:
        self.store.create_user("Hiro")
        decision = self.sm.handle_event(normalize_event(
            EventType.USER_SPEECH, "mic", {"name": "Hiro", "text": "I feel stressed"}
        ))
        self.assertEqual(decision.action, "ai_reason")
        self.assertFalse(decision.show_rating)
        self.assertEqual(self.sm.context.care_mode, CareMode.LOLLIPOP_CARE)

    def test_distress_and_comfort_activate_lollipop_mode(self) -> None:
        self.store.create_user("Hiro")
        ev = normalize_event(
            EventType.USER_SPEECH,
            "mic",
            {"name": "Hiro", "text": "Ow! I hurt my ankle and feel stressed."},
        )
        decision = self.sm.handle_event(ev)
        self.assertEqual(decision.action, "ai_reason")
        self.assertEqual(decision.ui_state, UIState.LOLLIPOP_MODE)
        self.assertTrue(decision.offer_lollipop)
        self.assertTrue(decision.show_rating)

    def test_surfing_intent_routes_to_surfing_state(self) -> None:
        self.store.create_user("Hiro")
        ev = normalize_event(
            EventType.USER_SPEECH,
            "mic",
            {"name": "Hiro", "text": "Search for how to treat a mild sprain"},
        )
        decision = self.sm.handle_event(ev)
        self.assertEqual(decision.ui_state, UIState.SURFING)
        self.assertTrue(decision.needs_surfing)

    def test_doctor_search_routes_to_web_with_optional_location(self) -> None:
        self.store.create_user("Hiro")
        location = {"latitude": 12.97, "longitude": 77.59}
        decision = self.sm.handle_event(normalize_event(
            EventType.USER_SPEECH,
            "mic",
            {"name": "Hiro", "text": "Find a doctor near me", "location": location},
        ))
        self.assertTrue(detect_doctor_search_intent("Find a doctor near me"))
        self.assertTrue(decision.needs_surfing)
        self.assertTrue(decision.doctor_search)
        self.assertEqual(decision.user_location, location)
        invalid = self.sm.handle_event(normalize_event(
            EventType.USER_SPEECH,
            "mic",
            {"name": "Hiro", "text": "Find a doctor near me", "location": {"latitude": 900}},
        ))
        self.assertIsNone(invalid.user_location)

    def test_exit_gate_blocks_until_satisfaction_phrase(self) -> None:
        self.store.create_user("Hiro")
        self.sm.handle_event(
            normalize_event(EventType.USER_SPEECH, "mic", {"name": "Hiro", "text": "Hi Hugo"})
        )
        self.assertTrue(self.sm.context.is_active)

        # Non-exit phrase keeps session open
        mid = self.sm.handle_event(
            normalize_event(EventType.USER_SPEECH, "mic", {"text": "Thanks, bye"})
        )
        self.assertNotEqual(mid.action, "close_session")
        self.assertTrue(self.sm.context.is_active)

        # Exact satisfaction phrase closes session
        close = self.sm.handle_event(
            normalize_event(
                EventType.USER_SPEECH,
                "mic",
                {"text": "I am satisfied with my care."},
            )
        )
        self.assertEqual(close.action, "close_session")
        self.assertEqual(close.ui_state, UIState.IDLE)


if __name__ == "__main__":
    unittest.main()
