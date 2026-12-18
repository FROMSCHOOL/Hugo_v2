"""Regression tests for ordered sentence delivery and single playback messages."""

import unittest
from unittest.mock import AsyncMock, patch

from hugo.config import HugoSettings
from hugo.ai.doctors import parse_provider_elements
from hugo.server.orchestrator import (
    HugoOrchestrator,
    _doctor_location_hint,
    _search_result_links,
)
from hugo.state.machine import EyeExpression, RoutingDecision, UIState
from hugo.tts import ChatterboxTurboEngine


class TestSpeechPipeline(unittest.IsolatedAsyncioTestCase):
    def test_provider_parser_uses_named_map_records_only(self) -> None:
        providers = parse_provider_elements(
            [
                {"type": "node", "id": 11, "lat": 30.0, "lon": -97.0,
                 "tags": {"name": "Central Family Clinic", "amenity": "clinic"}},
                {"type": "node", "id": 12, "lat": 30.001, "lon": -97.0,
                 "tags": {"amenity": "doctors"}},
            ],
            latitude=30.0,
            longitude=-97.0,
        )
        self.assertEqual([p.name for p in providers], ["Central Family Clinic"])
        self.assertEqual(providers[0].source_url, "https://www.openstreetmap.org/node/11")

    async def test_nearby_doctor_response_speaks_and_never_invents_names(self) -> None:
        settings = HugoSettings(db_path=":memory:", mock_serial=True, tts_backend="mock")
        orchestrator = HugoOrchestrator(settings)
        orchestrator._push_tablet = AsyncMock()
        orchestrator._speak_and_sync = AsyncMock()
        decision = RoutingDecision(
            action="ai_reason", ui_state=UIState.THINKING,
            eye_expression=EyeExpression.ATTENTIVE,
            prompt_text="Find doctors near me", doctor_search=True,
            user_location={"latitude": 30.0, "longitude": -97.0},
        )
        try:
            with patch("hugo.server.orchestrator.find_nearby_providers", new=AsyncMock(return_value=[])):
                await orchestrator._run_doctor_search(decision, None)
            call = orchestrator._speak_and_sync.await_args.kwargs
            self.assertIn("did not find any named provider listings", call["spoken_text"])
            self.assertNotIn("Dr A", call["spoken_text"])
            self.assertTrue(any("Google Maps" in item["title"] for item in call["search_links"]))
        finally:
            orchestrator.store.close()

    def test_doctor_search_links_are_safe_and_include_map_results(self) -> None:
        maps_url = "https://www.google.com/maps/search/?api=1&query=doctors"
        links = _search_result_links(
            "Verified source: https://clinic.example/appointments.", maps_url
        )
        self.assertEqual(links[0]["url"], "https://clinic.example/appointments")
        self.assertEqual(links[-1]["url"], maps_url)
        self.assertEqual(_doctor_location_hint("Find a dentist near me in Austin"), "Austin")
        self.assertEqual(_doctor_location_hint("Find a doctor near me"), "")

    async def test_sentence_audio_is_sent_in_order_as_one_speech(self) -> None:
        messages = []
        settings = HugoSettings(db_path=":memory:", mock_serial=True, tts_backend="mock")
        orchestrator = HugoOrchestrator(
            settings,
            broadcaster=lambda msg: _append(messages, msg),
            tts_engine=ChatterboxTurboEngine(backend="mock"),
        )
        orchestrator.arduino.stream_lipsync = AsyncMock()
        reply = (
            "First sentence confirms ordered voice delivery begins while Hugo prepares the rest. "
            "Second sentence follows directly after the first sentence without replaying anything. "
            "Third sentence finishes the complete response in its original order."
        )
        try:
            await orchestrator._speak_and_sync(
                spoken_text=reply,
                eye_expression="calm",
                ui_status="SPEAKING",
                post_ui_status="LISTENING",
            )
            await orchestrator._tts_task
            spoken = [m for m in messages if m.get("type") in ("speak", "speak_chunk")]
            self.assertGreater(len(spoken), 1)
            self.assertEqual([m["chunk_index"] for m in spoken], list(range(len(spoken))))
            self.assertEqual(len({m["speech_id"] for m in spoken}), 1)
            self.assertEqual(sum(m["type"] == "speak" for m in spoken), 1)
            self.assertTrue(spoken[-1]["is_final_chunk"])
            self.assertTrue(all(m["audio_wav_b64"] for m in spoken))
            self.assertTrue(all(m["speech_text"] for m in spoken))
            self.assertTrue(all(m["tts_voice"] == "mock" for m in spoken))
        finally:
            await orchestrator.interrupt_speech()
            orchestrator.store.close()


async def _append(messages, message):
    messages.append(message)


if __name__ == "__main__":
    unittest.main()
