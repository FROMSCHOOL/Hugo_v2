"""Unit tests for event normalization and the async priority event bus."""

import asyncio
import unittest

from hugo.events import AsyncEventBus, EventPriority, EventType, normalize_event


class TestEventModels(unittest.TestCase):
    def test_distress_gets_critical_priority(self) -> None:
        ev = normalize_event("AUDIO_DISTRESS", source="mic", payload={"transcript": "Ow!"})
        self.assertEqual(ev.event_type, EventType.AUDIO_DISTRESS)
        self.assertEqual(ev.priority, EventPriority.CRITICAL)

    def test_high_pain_rating_promotes_tablet_input_to_critical(self) -> None:
        ev = normalize_event(
            EventType.TABLET_INPUT,
            source="tablet",
            payload={"pain_rating": 8},
            high_pain_threshold=7,
        )
        self.assertEqual(ev.priority, EventPriority.CRITICAL)

    def test_camera_frame_gets_low_priority(self) -> None:
        ev = normalize_event(EventType.CAMERA_FRAME, source="tablet_cam")
        self.assertEqual(ev.priority, EventPriority.LOW)


class TestAsyncEventBus(unittest.IsolatedAsyncioTestCase):
    async def test_priority_ordering(self) -> None:
        bus = AsyncEventBus()
        order: list[EventType] = []

        async def record(ev):
            order.append(ev.event_type)

        bus.subscribe(record)

        await bus.publish(normalize_event(EventType.CAMERA_FRAME, "cam"))
        await bus.publish(normalize_event(EventType.SCHEDULED_TICK, "timer"))
        await bus.publish(normalize_event(EventType.PROXIMITY_DETECTED, "arduino"))
        await bus.publish(normalize_event(EventType.USER_SPEECH, "mic"))
        await bus.publish(normalize_event(EventType.AUDIO_DISTRESS, "mic"))

        for _ in range(5):
            await bus.dispatch_once()

        self.assertEqual(
            order,
            [
                EventType.AUDIO_DISTRESS,
                EventType.USER_SPEECH,
                EventType.PROXIMITY_DETECTED,
                EventType.CAMERA_FRAME,
                EventType.SCHEDULED_TICK,
            ],
        )


if __name__ == "__main__":
    unittest.main()
