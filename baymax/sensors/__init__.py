"""Sensor polling, baseline comparison, and audio distress detection."""

from baymax.sensors.distress import (
    DistressDetector,
    DistressResult,
    detect_acoustic_spike,
    detect_text_distress,
)
from baymax.sensors.scheduler import (
    AnomalyReport,
    ScheduledSensorLoop,
    SensorReading,
    compare_to_baseline,
)

__all__ = [
    "AnomalyReport",
    "DistressDetector",
    "DistressResult",
    "ScheduledSensorLoop",
    "SensorReading",
    "compare_to_baseline",
    "detect_acoustic_spike",
    "detect_text_distress",
]
