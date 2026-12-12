"""2D Occupancy-Grid Indoor SLAM mapper fusing odometry, 2x ultrasonic, and camera hints."""

from __future__ import annotations

import math
import time
from typing import Any


class OccupancyGridSLAM:
    """Lightweight 2D probabilistic log-odds occupancy grid for indoor navigation."""

    def __init__(self, size: int = 41, resolution_m: float = 0.15) -> None:
        self.size = size
        self.resolution_m = resolution_m
        self.origin = size // 2
        self.grid: list[list[float]] = [[0.0 for _ in range(size)] for _ in range(size)]
        self.x_m: float = 0.0
        self.y_m: float = 0.0
        self.theta_rad: float = 0.0
        self.last_step_ts: float = time.time()

    def _to_cell(self, xm: float, ym: float) -> tuple[int, int] | None:
        gx = int(round(xm / self.resolution_m)) + self.origin
        gy = int(round(ym / self.resolution_m)) + self.origin
        if 0 <= gx < self.size and 0 <= gy < self.size:
            return gx, gy
        return None

    def _raycast(self, rel_angle_rad: float, dist_cm: float) -> None:
        dist_m = max(0.05, min(2.5, dist_cm / 100.0))
        ang = self.theta_rad + rel_angle_rad
        steps = max(1, int(dist_m / (self.resolution_m * 0.5)))
        for s in range(1, steps + 1):
            r = (s / steps) * dist_m
            cell = self._to_cell(self.x_m + r * math.cos(ang), self.y_m + r * math.sin(ang))
            if cell is None:
                break
            gx, gy = cell
            if s < steps:
                self.grid[gy][gx] = max(-3.0, self.grid[gy][gx] - 0.25)
            elif dist_cm < 180.0:
                self.grid[gy][gx] = min(4.0, self.grid[gy][gx] + 0.95)

    def step(
        self,
        *,
        cmd: str,
        speed: int,
        left_cm: float,
        right_cm: float,
        cam_obstacle_center: bool = False,
        now: float | None = None,
    ) -> None:
        t = now if now is not None else time.time()
        dt = max(0.0, min(1.5, t - self.last_step_ts))
        self.last_step_ts = t

        v = (speed / 255.0) * 0.35  # ~0.35 m/s max indoor speed
        w = (speed / 255.0) * 1.4   # ~1.4 rad/s turn rate
        if cmd == "FORWARD":
            self.x_m += v * dt * math.cos(self.theta_rad)
            self.y_m += v * dt * math.sin(self.theta_rad)
        elif cmd == "BACKWARD":
            self.x_m -= v * dt * math.cos(self.theta_rad)
            self.y_m -= v * dt * math.sin(self.theta_rad)
        elif cmd == "LEFT":
            self.theta_rad += w * dt
        elif cmd == "RIGHT":
            self.theta_rad -= w * dt

        self._raycast(0.35, left_cm)
        self._raycast(-0.35, right_cm)
        if cam_obstacle_center:
            self._raycast(0.0, 55.0)

    def snapshot(self) -> dict[str, Any]:
        occupied = sum(1 for row in self.grid for v in row if v >= 0.5)
        free = sum(1 for row in self.grid for v in row if v <= -0.25)
        return {
            "x_m": round(self.x_m, 2),
            "y_m": round(self.y_m, 2),
            "heading_deg": round((math.degrees(self.theta_rad) % 360.0), 1),
            "occupied_cells": occupied,
            "free_cells": free,
            "grid_size": self.size,
            "resolution_m": self.resolution_m,
        }
