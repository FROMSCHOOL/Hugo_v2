"""Autonomous obstacle avoidance, camera+ultrasonic Follow-Me, and manual admin drive control."""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any

import cv2
import numpy as np

from hugo.drive.slam import OccupancyGridSLAM


class DriveMode(str, Enum):
    STOPPED = "STOPPED"
    MANUAL = "MANUAL"
    OBSTACLE_AVOID = "OBSTACLE_AVOID"
    FOLLOW_ME = "FOLLOW_ME"


@dataclass(slots=True)
class DriveCommand:
    cmd: str  # FORWARD | BACKWARD | LEFT | RIGHT | STOP
    speed: int = 0
    reason: str = ""


@dataclass(slots=True)
class VisionTrackResult:
    person_detected: bool = False
    person_dx: float = 0.0  # -1.0 (left) .. 0.0 (center) .. +1.0 (right)
    person_area: float = 0.0  # fraction of frame area [0..1]
    cam_obstacle_center: bool = False


_FACE_CASCADE: cv2.CascadeClassifier | None = None


def _get_face_cascade() -> Any | None:
    global _FACE_CASCADE
    if _FACE_CASCADE is None:
        cls = getattr(cv2, "CascadeClassifier", None)
        data_mod = getattr(cv2, "data", None)
        if cls is None or data_mod is None:
            return None
        xml = data_mod.haarcascades + "haarcascade_frontalface_default.xml"
        cascade = cls(xml)
        if not cascade.empty():
            _FACE_CASCADE = cascade
    return _FACE_CASCADE


def analyze_frame_for_follow_and_obstacle(frame_b64: str) -> VisionTrackResult:
    """Detect person horizontal offset/area for Follow-Me and center clutter for obstacle hints."""
    if not frame_b64:
        return VisionTrackResult()
    try:
        raw = frame_b64.split(",", 1)[-1]
        buf = np.frombuffer(base64.b64decode(raw), dtype=np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            return VisionTrackResult()
    except Exception:
        return VisionTrackResult()

    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Check center region edge density as a lightweight camera obstacle/wall hint
    ch0, ch1 = int(h * 0.3), int(h * 0.75)
    cw0, cw1 = int(w * 0.3), int(w * 0.7)
    center_crop = gray[ch0:ch1, cw0:cw1]
    cam_obstacle = False
    if center_crop.size > 0:
        lap_var = float(cv2.Laplacian(center_crop, cv2.CV_64F).var())
        # Very low texture (flat wall very close) -> obstacle hint
        cam_obstacle = lap_var < 18.0

    cascade = _get_face_cascade()
    if cascade is not None:
        faces = cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(28, 28))
        if len(faces) > 0:
            x, y, fw, fh = max(faces, key=lambda r: int(r[2]) * int(r[3]))
            cx = x + fw * 0.5
            dx = (cx - (w * 0.5)) / max(1.0, w * 0.5)
            area = float(fw * fh) / float(max(1, w * h))
            return VisionTrackResult(
                person_detected=True,
                person_dx=round(max(-1.0, min(1.0, dx)), 3),
                person_area=round(area, 4),
                cam_obstacle_center=False,
            )

    # Always-available OpenCV fallback: YCrCb skin/person contour tracker for Follow-Me
    try:
        ycrcb = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
        mask = cv2.inRange(ycrcb, np.array([0, 133, 77], dtype=np.uint8), np.array([255, 173, 127], dtype=np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if contours:
            largest = max(contours, key=cv2.contourArea)
            c_area = float(cv2.contourArea(largest))
            frame_area = float(max(1, w * h))
            if c_area / frame_area >= 0.015:
                x, y, fw, fh = cv2.boundingRect(largest)
                cx = x + fw * 0.5
                dx = (cx - (w * 0.5)) / max(1.0, w * 0.5)
                return VisionTrackResult(
                    person_detected=True,
                    person_dx=round(max(-1.0, min(1.0, dx)), 3),
                    person_area=round(c_area / frame_area, 4),
                    cam_obstacle_center=False,
                )
    except Exception:
        pass

    return VisionTrackResult(cam_obstacle_center=cam_obstacle)


class DriveController:
    """Computes L298N drive commands from mode, 2x ultrasonic sensors, and tablet camera."""

    def __init__(self) -> None:
        self.mode: DriveMode = DriveMode.STOPPED
        self.manual_cmd: str = "STOP"
        self.manual_speed: int = 160
        self.left_cm: float = 120.0
        self.right_cm: float = 120.0
        self.vision: VisionTrackResult = VisionTrackResult()
        self.last_vision_ts: float = 0.0
        self.last_sensor_ts: float = 0.0
        self.last_command: DriveCommand = DriveCommand(cmd="STOP", speed=0, reason="init")
        self.slam: OccupancyGridSLAM = OccupancyGridSLAM()

    def set_mode(self, mode: str) -> DriveMode:
        normalized = mode.strip().upper()
        self.mode = DriveMode(normalized)
        if self.mode == DriveMode.STOPPED:
            self.manual_cmd = "STOP"
        return self.mode

    def set_manual(self, cmd: str, speed: int = 160) -> DriveCommand:
        self.mode = DriveMode.MANUAL
        valid = {"FORWARD", "BACKWARD", "LEFT", "RIGHT", "STOP"}
        c = cmd.strip().upper()
        self.manual_cmd = c if c in valid else "STOP"
        self.manual_speed = max(0, min(255, int(speed)))
        return self.compute_command()

    def update_ultrasonic(self, left_cm: float | None, right_cm: float | None) -> None:
        if left_cm is not None:
            self.left_cm = max(2.0, float(left_cm))
        if right_cm is not None:
            self.right_cm = max(2.0, float(right_cm))
        self.last_sensor_ts = time.time()

    def update_vision(self, result: VisionTrackResult) -> None:
        self.vision = result
        self.last_vision_ts = time.time()

    def compute_command(self) -> DriveCommand:
        min_cm = min(self.left_cm, self.right_cm)

        if self.mode == DriveMode.STOPPED:
            cmd = DriveCommand("STOP", 0, "stopped")

        elif self.mode == DriveMode.MANUAL:
            if self.manual_cmd == "FORWARD" and min_cm < 20.0:
                cmd = DriveCommand("STOP", 0, f"safety_stop({min_cm:.0f}cm)")
            elif self.manual_cmd == "STOP":
                cmd = DriveCommand("STOP", 0, "manual_stop")
            else:
                cmd = DriveCommand(self.manual_cmd, self.manual_speed, "manual")

        elif self.mode == DriveMode.OBSTACLE_AVOID:
            if min_cm < 28.0:
                turn = "LEFT" if self.left_cm > self.right_cm else "RIGHT"
                cmd = DriveCommand(turn, 165, f"avoid_close(L={self.left_cm:.0f},R={self.right_cm:.0f})")
            elif self.left_cm < 42.0:
                cmd = DriveCommand("RIGHT", 155, f"avoid_left({self.left_cm:.0f}cm)")
            elif self.right_cm < 42.0:
                cmd = DriveCommand("LEFT", 155, f"avoid_right({self.right_cm:.0f}cm)")
            elif self.vision.cam_obstacle_center:
                turn = "LEFT" if self.left_cm >= self.right_cm else "RIGHT"
                cmd = DriveCommand(turn, 150, "cam_obstacle_center")
            else:
                cmd = DriveCommand("FORWARD", 150, "clear_path")

        elif self.mode == DriveMode.FOLLOW_ME:
            # Expire stale person lock after 2.5s
            person_fresh = (time.time() - self.last_vision_ts) < 2.5 and self.vision.person_detected
            if min_cm < 32.0:
                if person_fresh and self.vision.person_area > 0.12:
                    cmd = DriveCommand("STOP", 0, f"reached_user({min_cm:.0f}cm)")
                else:
                    turn = "LEFT" if self.left_cm > self.right_cm else "RIGHT"
                    cmd = DriveCommand(turn, 150, f"follow_avoid(L={self.left_cm:.0f},R={self.right_cm:.0f})")
            elif not person_fresh:
                cmd = DriveCommand("STOP", 0, "searching_user")
            elif self.vision.person_area > 0.22:
                cmd = DriveCommand("STOP", 0, "user_in_range")
            elif self.vision.person_dx < -0.18:
                cmd = DriveCommand("LEFT", 145, f"track_left(dx={self.vision.person_dx:.2f})")
            elif self.vision.person_dx > 0.18:
                cmd = DriveCommand("RIGHT", 145, f"track_right(dx={self.vision.person_dx:.2f})")
            else:
                cmd = DriveCommand("FORWARD", 145, f"follow_forward(area={self.vision.person_area:.2f})")

        else:
            cmd = DriveCommand("STOP", 0, "unknown_mode")

        self.last_command = cmd
        self.slam.step(
            cmd=cmd.cmd,
            speed=cmd.speed,
            left_cm=self.left_cm,
            right_cm=self.right_cm,
            cam_obstacle_center=self.vision.cam_obstacle_center,
        )
        return cmd

    def snapshot(self) -> dict[str, Any]:
        cmd = self.compute_command()
        return {
            "mode": self.mode.value,
            "cmd": cmd.cmd,
            "speed": cmd.speed,
            "reason": cmd.reason,
            "left_cm": round(self.left_cm, 1),
            "right_cm": round(self.right_cm, 1),
            "person_detected": self.vision.person_detected,
            "person_dx": self.vision.person_dx,
            "person_area": self.vision.person_area,
            "cam_obstacle_center": self.vision.cam_obstacle_center,
            "slam": self.slam.snapshot(),
        }
