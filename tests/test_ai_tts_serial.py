"""Unit tests for Hack Club AI JSON parsing, Chatterbox-Turbo mock TTS, lip-sync, and serial protocol."""

import unittest

from baymax.ai import build_search_query, parse_ai_response
from baymax.events import AsyncEventBus, EventType
from baymax.serial_bridge import ArduinoSerialBridge, format_led_command, parse_arduino_line
from baymax.tts import ChatterboxTurboEngine, extract_lipsync_frames, sanitize_tagged_script


class TestAIAndTTSAndSerial(unittest.TestCase):
    def test_parse_ai_response_with_fences(self) -> None:
        raw = """```json
        {
          "spoken_text": "I cannot give a hug, [chuckle] so please take a lollipop.",
          "ui_status": "LOLLIPOP_MODE",
          "eye_expression": "caring",
          "offer_lollipop": true,
          "show_rating": true,
          "results_summary": "Comfort mode activated.",
          "training_or_care_steps": ["Breathe slowly", "Enjoy a lollipop"]
        }
        ```"""
        parsed = parse_ai_response(raw)
        self.assertTrue(parsed.offer_lollipop)
        self.assertEqual(parsed.eye_expression, "caring")
        self.assertEqual(len(parsed.training_or_care_steps), 2)

    def test_build_search_query_strips_filler(self) -> None:
        self.assertEqual(
            build_search_query("Hey Baymax please look up headache relief"),
            "headache relief",
        )

    def test_tts_mock_and_lipsync_frames(self) -> None:
        cleaned = sanitize_tagged_script("Hello [chuckle] world [unknown_tag]!")
        self.assertIn("[chuckle]", cleaned)
        self.assertNotIn("[unknown_tag]", cleaned)

        engine = ChatterboxTurboEngine(backend="mock")
        speech = engine.synthesize("Hello Hiro. [chuckle] How are you feeling?")
        self.assertGreater(len(speech.wav_bytes), 44)

        frames = extract_lipsync_frames(speech.wav_bytes, fps=30)
        self.assertGreater(len(frames), 5)
        self.assertEqual(frames[-1].amplitude, 0.0)
        self.assertEqual(frames[-1].viseme, "closed")

    def test_serial_format_and_parse(self) -> None:
        cmd = format_led_command("caring", 0.75)
        self.assertEqual(cmd, '{"eye":"caring","mouth":0.75}\n')
        parsed = parse_arduino_line('{"event":"PROXIMITY_DETECTED","distance_cm":42.5}')
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["distance_cm"], 42.5)


class TestSerialBridgeAsync(unittest.IsolatedAsyncioTestCase):
    async def test_incoming_proximity_publishes_to_bus(self) -> None:
        bus = AsyncEventBus()
        bridge = ArduinoSerialBridge(bus, mock=True, proximity_threshold_cm=80.0)
        await bridge.handle_incoming_line('{"event":"PROXIMITY_DETECTED","distance_cm":55.0}')
        self.assertEqual(bus.pending_count, 1)
        ev = await bus.dispatch_once()
        self.assertEqual(ev.event_type, EventType.PROXIMITY_DETECTED)


if __name__ == "__main__":
    unittest.main()
