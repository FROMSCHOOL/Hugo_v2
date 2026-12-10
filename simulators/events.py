"""Simulated HC-SR04, DHT, distress, lollipop, rating, and exit-gate events."""

from __future__ import annotations

from bus.events import SpineEvent, SpineEventType


def sim_proximity(distance_cm: float = 55.0, *, face_embedding: list[float] | None = None) -> SpineEvent:
    payload: dict[str, object] = {"distance_cm": distance_cm}
    if face_embedding is not None:
        payload["face_embedding"] = face_embedding
    return SpineEvent.create(SpineEventType.PROXIMITY_SEEN, payload, source="sim_hcsr04")


def sim_dht_reading(temp_c: float = 24.0, humidity_pct: float = 52.0) -> SpineEvent:
    return SpineEvent.create(
        SpineEventType.SENSOR_TICK,
        {"temp_c": temp_c, "humidity_pct": humidity_pct},
        source="sim_dht",
    )


def sim_utterance(text: str, *, face_embedding: list[float] | None = None) -> SpineEvent:
    payload: dict[str, object] = {"text": text}
    if face_embedding is not None:
        payload["face_embedding"] = face_embedding
    return SpineEvent.create(SpineEventType.USER_UTTERANCE, payload, source="sim_mic")


def sim_distress_ow(text: str = "Ow!") -> SpineEvent:
    return SpineEvent.create(SpineEventType.DISTRESS_OW, {"text": text}, source="sim_audio_distress")


def sim_lollipop_request(text: str = "I feel stressed, can I get a hug?") -> SpineEvent:
    return SpineEvent.create(SpineEventType.LOLLIPOP_REQUEST, {"text": text}, source="sim_tablet")


def sim_rating(pain_rating: int = 3, satisfaction_rating: int = 5) -> SpineEvent:
    return SpineEvent.create(
        SpineEventType.RATING_SUBMITTED,
        {"pain_rating": pain_rating, "satisfaction_rating": satisfaction_rating},
        source="sim_tablet",
    )


def sim_satisfied_exit() -> SpineEvent:
    return SpineEvent.create(
        SpineEventType.SATISFIED_EXIT,
        {"text": "I am satisfied with my care"},
        source="sim_tablet",
    )
