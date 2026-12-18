"""Unit tests for Hack Club AI JSON parsing, Chatterbox-Turbo mock TTS, lip-sync, and Mega serial protocol."""

import unittest

from hugo.ai import build_search_query, parse_ai_response
from hugo.events import AsyncEventBus, EventType
from hugo.sensors import ScheduledSensorLoop
from hugo.db import ProfileStore
from hugo.serial_bridge import (
    ArduinoSerialBridge,
    format_arm_command,
    format_mouth_command,
    format_state_command,
    parse_arduino_line,
)
from hugo.tts import ChatterboxTurboEngine, extract_lipsync_frames, sanitize_tagged_script
from hugo.tts.engine import split_sentences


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
        self.assertEqual(parsed.arm_gesture, "OFFER_LOLLIPOP")
        self.assertEqual(len(parsed.training_or_care_steps), 2)

    def test_build_search_query_strips_filler(self) -> None:
        self.assertEqual(
            build_search_query("Hey Hugo please look up headache relief"),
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

        chunks = split_sentences("Hello there, I am Hugo. [sigh] Let us take a slow deep breath together! How do you feel?")
        self.assertGreaterEqual(len(chunks), 2)

    def test_mega_serial_format_and_parse(self) -> None:
        self.assertEqual(format_state_command("SURFING"), "STATE:SURFING\n")
        self.assertEqual(format_state_command("caring"), "STATE:LOLLIPOP_MODE\n")
        self.assertEqual(format_mouth_command(0.65), "MOUTH:0.65\n")
        self.assertEqual(format_arm_command("GREET_WAVE"), "ARM:WAVE\n")
        self.assertEqual(format_arm_command("HOME_IDLE"), "ARM:REST\n")
        self.assertEqual(format_arm_command("OFFER_LOLLIPOP"), "ARM:OFFER_LOLLIPOP\n")

        prox = parse_arduino_line("EVT:PROXIMITY:62")
        self.assertEqual(prox, {"event": "PROXIMITY_DETECTED", "distance_cm": 62.0})

        sens = parse_arduino_line("SENS:TEMP:27.4,HUM:64")
        self.assertEqual(
            sens,
            {"event": "SENSOR_TELEMETRY", "temp_c": 27.4, "humidity_pct": 64.0},
        )
        sens_with_dist = parse_arduino_line("SENS:DIST:42,TEMP:27.4,HUM:64")
        self.assertEqual(
            sens_with_dist,
            {"event": "SENSOR_TELEMETRY", "distance_cm": 42.0, "temp_c": 27.4, "humidity_pct": 64.0},
        )

        pose = parse_arduino_line("POSE:OFFER_LOLLIPOP")
        self.assertEqual(pose, {"event": "POSE_STATUS", "pose": "OFFER_LOLLIPOP"})


class TestSerialBridgeAsync(unittest.IsolatedAsyncioTestCase):
    async def test_incoming_proximity_and_telemetry_update_bus_and_sensors(self) -> None:
        bus = AsyncEventBus()
        store = ProfileStore(":memory:")
        sensor_loop = ScheduledSensorLoop(bus, store)
        bridge = ArduinoSerialBridge(bus, sensor_loop, mock=True, proximity_threshold_cm=80.0)

        await bridge.handle_incoming_line("EVT:PROXIMITY:62")
        self.assertEqual(bus.pending_count, 1)
        ev = await bus.dispatch_once()
        self.assertEqual(ev.event_type, EventType.PROXIMITY_DETECTED)
        self.assertEqual(ev.payload["distance_cm"], 62.0)

        await bridge.handle_incoming_line("SENS:TEMP:27.4,HUM:64")
        self.assertEqual(sensor_loop.latest_reading.temp_c, 27.4)
        self.assertEqual(sensor_loop.latest_reading.humidity_pct, 64.0)

        await bridge.handle_incoming_line("1,0,26.4,54.0,312")
        self.assertEqual(sensor_loop.latest_reading.ecg_raw, 1.0)
        self.assertEqual(sensor_loop.latest_reading.ecg_leads_off, False)
        self.assertEqual(sensor_loop.latest_reading.temp_c, 26.4)
        self.assertEqual(sensor_loop.latest_reading.humidity_pct, 54.0)
        self.assertEqual(sensor_loop.latest_reading.mq135_raw, 312.0)

        await bridge.handle_incoming_line("0,1,27.1,55.2,400")
        self.assertEqual(sensor_loop.latest_reading.ecg_raw, 0.0)
        self.assertEqual(sensor_loop.latest_reading.ecg_leads_off, True)
        self.assertEqual(sensor_loop.latest_reading.mq135_raw, 400.0)

        await bridge.handle_incoming_line("0,26.8,356")
        self.assertEqual(sensor_loop.latest_reading.ecg_raw, 0.0)
        self.assertEqual(sensor_loop.latest_reading.temp_c, 26.8)
        self.assertEqual(sensor_loop.latest_reading.mq135_raw, 356.0)

        from hugo.sensors.scheduler import assess_safety_status

        self.assertEqual(assess_safety_status({"temp_c": 26.5, "humidity_pct": 50.0, "mq135_raw": 320.0})["level"], "SAFE")
        self.assertEqual(assess_safety_status({"temp_c": 26.5, "mq135_raw": 480.0})["level"], "CAUTION")
        self.assertEqual(assess_safety_status({"temp_c": 39.0, "mq135_raw": 700.0})["level"], "HARMFUL")

        from hugo.sensors.biomarkers import predict_respiratory_and_cough_risk

        low_risk = predict_respiratory_and_cough_risk({"temp_c": 25.0, "humidity_pct": 48.0, "mq135_raw": 300.0})
        self.assertEqual(low_risk["cough_risk_level"], "LOW")
        high_risk = predict_respiratory_and_cough_risk(
            {"temp_c": 15.0, "humidity_pct": 22.0, "mq135_raw": 680.0},
            cough_detected=True,
        )
        self.assertEqual(high_risk["cough_risk_level"], "HIGH")

        await bridge.handle_incoming_line("POSE:OFFER_LOLLIPOP")
        self.assertEqual(bridge.latest_pose, "OFFER_LOLLIPOP")

        await bridge.send_arm_gesture("OFFER_LOLLIPOP")
        await bridge.send_led_state("LOLLIPOP_MODE", 0.65)
        self.assertIn("ARM:OFFER_LOLLIPOP", bridge.sent_commands)
        self.assertIn("STATE:LOLLIPOP_MODE", bridge.sent_commands)
        self.assertIn("MOUTH:0.65", bridge.sent_commands)

        store.close()


if __name__ == "__main__":
    unittest.main()
