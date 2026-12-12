"""Unit tests for Hugo DriveController (Manual, 2x Ultrasonic Obstacle Avoid, Camera Follow-Me)."""

import time
import unittest

from hugo.drive.controller import DriveController, DriveMode, VisionTrackResult


class TestDriveController(unittest.TestCase):
    def test_manual_drive_and_safety_stop(self) -> None:
        dc = DriveController()
        cmd = dc.set_manual("FORWARD", speed=180)
        self.assertEqual(dc.mode, DriveMode.MANUAL)
        self.assertEqual(cmd.cmd, "FORWARD")
        self.assertEqual(cmd.speed, 180)

        dc.update_ultrasonic(15.0, 90.0)
        safe_cmd = dc.compute_command()
        self.assertEqual(safe_cmd.cmd, "STOP")

    def test_obstacle_avoid_turns_away_from_closer_sensor(self) -> None:
        dc = DriveController()
        dc.set_mode("OBSTACLE_AVOID")
        dc.update_ultrasonic(25.0, 110.0)
        self.assertEqual(dc.compute_command().cmd, "RIGHT")

        dc.update_ultrasonic(110.0, 25.0)
        self.assertEqual(dc.compute_command().cmd, "LEFT")

        dc.update_ultrasonic(120.0, 120.0)
        self.assertEqual(dc.compute_command().cmd, "FORWARD")

    def test_follow_me_tracks_person_dx_and_stops_when_close(self) -> None:
        dc = DriveController()
        dc.set_mode("FOLLOW_ME")
        dc.update_ultrasonic(100.0, 100.0)

        dc.update_vision(VisionTrackResult(person_detected=True, person_dx=-0.5, person_area=0.05))
        self.assertEqual(dc.compute_command().cmd, "LEFT")

        dc.update_vision(VisionTrackResult(person_detected=True, person_dx=0.5, person_area=0.05))
        self.assertEqual(dc.compute_command().cmd, "RIGHT")

        dc.update_vision(VisionTrackResult(person_detected=True, person_dx=0.02, person_area=0.06))
        self.assertEqual(dc.compute_command().cmd, "FORWARD")

        dc.update_vision(VisionTrackResult(person_detected=True, person_dx=0.0, person_area=0.25))
        self.assertEqual(dc.compute_command().cmd, "STOP")


if __name__ == "__main__":
    unittest.main()
