"""SQLite store for Hugo user profiles, baselines, sensor logs, and sessions."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_BASELINE: dict[str, dict[str, float]] = {
    "temp_c": {"min": 18.0, "max": 28.0},
    "humidity_pct": {"min": 25.0, "max": 70.0},
    "heart_rate_bpm": {"min": 50.0, "max": 110.0},
    "ecg_raw": {"min": 200.0, "max": 3600.0},
    "emg_raw": {"min": 0.0, "max": 2600.0},
    "mq135_raw": {"min": 0.0, "max": 2200.0},
}


@dataclass(slots=True)
class UserProfile:
    """Stored profile for a recognized Hugo user."""

    person_id: str
    name: str
    baseline: dict[str, dict[str, float]] = field(
        default_factory=lambda: json.loads(json.dumps(DEFAULT_BASELINE))
    )
    preferences: dict[str, Any] = field(
        default_factory=lambda: {"lollipop_flavor": "cherry", "comfort_mode": "lollipop"}
    )
    medical_profile: dict[str, Any] = field(default_factory=dict)
    face_embedding: list[float] | None = None
    voice_signature: list[float] | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)


@dataclass(slots=True)
class SessionRecord:
    """Completed or active care session telemetry and rating record."""

    session_id: str
    person_id: str
    started_at: float
    ended_at: float | None = None
    pain_rating: int | None = None
    satisfaction_rating: int | None = None
    offered_lollipop: bool = False
    satisfaction_confirmed: bool = False
    summary: str = ""
    sensor_snapshot: dict[str, Any] = field(default_factory=dict)


class ProfileStore:
    """SQLite-backed store for user profiles, baselines, sensor telemetry, and sessions."""

    def __init__(self, db_path: str | Path = "data/hugo.db") -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    person_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    baseline_json TEXT NOT NULL,
                    preferences_json TEXT NOT NULL,
                    face_embedding_json TEXT,
                    voice_signature_json TEXT,
                    medical_profile_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    person_id TEXT NOT NULL,
                    started_at REAL NOT NULL,
                    ended_at REAL,
                    pain_rating INTEGER,
                    satisfaction_rating INTEGER,
                    offered_lollipop INTEGER NOT NULL DEFAULT 0,
                    satisfaction_confirmed INTEGER NOT NULL DEFAULT 0,
                    summary TEXT NOT NULL DEFAULT '',
                    sensor_snapshot_json TEXT NOT NULL DEFAULT '{}',
                    FOREIGN KEY (person_id) REFERENCES users (person_id)
                );

                CREATE TABLE IF NOT EXISTS sensor_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person_id TEXT,
                    timestamp REAL NOT NULL,
                    readings_json TEXT NOT NULL,
                    anomaly INTEGER NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS care_dataset (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person_id TEXT,
                    user_name TEXT NOT NULL DEFAULT '',
                    pain_rating INTEGER,
                    problem_text TEXT NOT NULL DEFAULT '',
                    care_response TEXT NOT NULL DEFAULT '',
                    remedies_json TEXT NOT NULL DEFAULT '[]',
                    recorded_at REAL NOT NULL
                );
                """
            )
            cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(users)").fetchall()}
            if "medical_profile_json" not in cols:
                self._conn.execute(
                    "ALTER TABLE users ADD COLUMN medical_profile_json TEXT NOT NULL DEFAULT '{}'"
                )

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()

    def create_user(
        self,
        name: str,
        *,
        person_id: str | None = None,
        baseline: dict[str, dict[str, float]] | None = None,
        preferences: dict[str, Any] | None = None,
        face_embedding: list[float] | None = None,
        voice_signature: list[float] | None = None,
    ) -> UserProfile:
        """Insert a new user profile and return it."""
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("User name cannot be empty")
        now = time.time()
        profile = UserProfile(
            person_id=person_id or f"usr_{uuid.uuid4().hex[:10]}",
            name=clean_name,
            baseline=baseline or json.loads(json.dumps(DEFAULT_BASELINE)),
            preferences=preferences or {"lollipop_flavor": "cherry", "comfort_mode": "lollipop"},
            face_embedding=face_embedding,
            voice_signature=voice_signature,
            created_at=now,
            updated_at=now,
        )
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO users (
                    person_id, name, baseline_json, preferences_json,
                    face_embedding_json, voice_signature_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profile.person_id,
                    profile.name,
                    json.dumps(profile.baseline),
                    json.dumps(profile.preferences),
                    json.dumps(profile.face_embedding) if profile.face_embedding is not None else None,
                    json.dumps(profile.voice_signature) if profile.voice_signature is not None else None,
                    profile.created_at,
                    profile.updated_at,
                ),
            )
        return profile

    def _row_to_user(self, row: sqlite3.Row) -> UserProfile:
        return UserProfile(
            person_id=row["person_id"],
            name=row["name"],
            baseline=json.loads(row["baseline_json"]),
            preferences=json.loads(row["preferences_json"]),
            medical_profile=json.loads(row["medical_profile_json"]) if "medical_profile_json" in row.keys() and row["medical_profile_json"] else {},
            face_embedding=(
                json.loads(row["face_embedding_json"])
                if row["face_embedding_json"] is not None
                else None
            ),
            voice_signature=(
                json.loads(row["voice_signature_json"])
                if row["voice_signature_json"] is not None
                else None
            ),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_user(self, person_id: str) -> UserProfile | None:
        """Fetch a user profile by person_id."""
        row = self._conn.execute(
            "SELECT * FROM users WHERE person_id = ?", (person_id,)
        ).fetchone()
        return self._row_to_user(row) if row else None

    def get_user_by_name(self, name: str) -> UserProfile | None:
        """Case-insensitive lookup of a user profile by name."""
        row = self._conn.execute(
            "SELECT * FROM users WHERE LOWER(name) = LOWER(?)", (name.strip(),)
        ).fetchone()
        return self._row_to_user(row) if row else None

    def list_users(self) -> list[UserProfile]:
        """Return all stored user profiles."""
        rows = self._conn.execute("SELECT * FROM users ORDER BY created_at ASC").fetchall()
        return [self._row_to_user(row) for row in rows]

    def update_user_baseline(
        self, person_id: str, baseline: dict[str, dict[str, float]]
    ) -> None:
        """Update a user's saved sensor baseline."""
        with self._conn:
            self._conn.execute(
                "UPDATE users SET baseline_json = ?, updated_at = ? WHERE person_id = ?",
                (json.dumps(baseline), time.time(), person_id),
            )

    def update_user_medical_profile(
        self, person_id: str, updates: dict[str, Any]
    ) -> dict[str, Any]:
        """Merge medical intake fields (age, allergies, medications, conditions) into SQLite."""
        user = self.get_user(person_id)
        merged = dict(user.medical_profile) if user else {}
        for k, v in updates.items():
            if v is not None and v != "" and v != []:
                merged[k] = v
        with self._conn:
            self._conn.execute(
                "UPDATE users SET medical_profile_json = ?, updated_at = ? WHERE person_id = ?",
                (json.dumps(merged), time.time(), person_id),
            )
        return merged

    def log_sensor_reading(
        self,
        readings: dict[str, Any],
        *,
        person_id: str | None = None,
        anomaly: bool = False,
        notes: str = "",
    ) -> None:
        """Persist a scheduled or manual sensor reading."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO sensor_logs (person_id, timestamp, readings_json, anomaly, notes)
                VALUES (?, ?, ?, ?, ?)
                """,
                (person_id, time.time(), json.dumps(readings), int(anomaly), notes),
            )

    def save_session(self, record: SessionRecord) -> None:
        """Insert or update a care session record."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO sessions (
                    session_id, person_id, started_at, ended_at,
                    pain_rating, satisfaction_rating, offered_lollipop,
                    satisfaction_confirmed, summary, sensor_snapshot_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    ended_at = excluded.ended_at,
                    pain_rating = excluded.pain_rating,
                    satisfaction_rating = excluded.satisfaction_rating,
                    offered_lollipop = excluded.offered_lollipop,
                    satisfaction_confirmed = excluded.satisfaction_confirmed,
                    summary = excluded.summary,
                    sensor_snapshot_json = excluded.sensor_snapshot_json
                """,
                (
                    record.session_id,
                    record.person_id,
                    record.started_at,
                    record.ended_at,
                    record.pain_rating,
                    record.satisfaction_rating,
                    int(record.offered_lollipop),
                    int(record.satisfaction_confirmed),
                    record.summary,
                    json.dumps(record.sensor_snapshot),
                ),
            )

    def get_user_sessions(self, person_id: str, limit: int = 10) -> list[SessionRecord]:
        """Return recent care sessions for a user, newest first."""
        rows = self._conn.execute(
            """
            SELECT * FROM sessions
            WHERE person_id = ?
            ORDER BY started_at DESC
            LIMIT ?
            """,
            (person_id, limit),
        ).fetchall()
        return [
            SessionRecord(
                session_id=row["session_id"],
                person_id=row["person_id"],
                started_at=row["started_at"],
                ended_at=row["ended_at"],
                pain_rating=row["pain_rating"],
                satisfaction_rating=row["satisfaction_rating"],
                offered_lollipop=bool(row["offered_lollipop"]),
                satisfaction_confirmed=bool(row["satisfaction_confirmed"]),
                summary=row["summary"],
                sensor_snapshot=json.loads(row["sensor_snapshot_json"]),
            )
            for row in rows
        ]

    def list_recent_sessions(self, limit: int = 30) -> list[SessionRecord]:
        """Return recent care sessions across all users, newest first."""
        rows = self._conn.execute(
            "SELECT * FROM sessions ORDER BY started_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            SessionRecord(
                session_id=row["session_id"],
                person_id=row["person_id"],
                started_at=row["started_at"],
                ended_at=row["ended_at"],
                pain_rating=row["pain_rating"],
                satisfaction_rating=row["satisfaction_rating"],
                offered_lollipop=bool(row["offered_lollipop"]),
                satisfaction_confirmed=bool(row["satisfaction_confirmed"]),
                summary=row["summary"],
                sensor_snapshot=json.loads(row["sensor_snapshot_json"]),
            )
            for row in rows
        ]

    def list_recent_sensor_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent sensor logs across all users, newest first."""
        rows = self._conn.execute(
            "SELECT * FROM sensor_logs ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "person_id": r["person_id"],
                "timestamp": float(r["timestamp"]),
                "readings": json.loads(r["readings_json"]),
                "anomaly": bool(r["anomaly"]),
                "notes": r["notes"],
            }
            for r in rows
        ]

    def save_care_dataset_entry(
        self,
        *,
        person_id: str | None,
        user_name: str,
        pain_rating: int | None,
        problem_text: str,
        care_response: str,
        remedies: list[str],
    ) -> None:
        """Persist symptom/pain check-in & remedy suggestions to SQLite and JSONL dataset."""
        now = time.time()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO care_dataset (
                    person_id, user_name, pain_rating, problem_text, care_response, remedies_json, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (person_id, user_name, pain_rating, problem_text, care_response, json.dumps(remedies), now),
            )
        jsonl_path = (
            Path(self._db_path).parent / "hugo_care_dataset.jsonl"
            if self._db_path != ":memory:"
            else Path("data") / "hugo_care_dataset.jsonl"
        )
        record = {
            "recorded_at": now,
            "person_id": person_id,
            "user_name": user_name,
            "pain_rating": pain_rating,
            "problem_text": problem_text,
            "care_response": care_response,
            "remedies": remedies,
        }
        try:
            jsonl_path.parent.mkdir(parents=True, exist_ok=True)
            with jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def list_care_dataset(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent care dataset entries (pain, problem, remedies), newest first."""
        rows = self._conn.execute(
            "SELECT * FROM care_dataset ORDER BY recorded_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "person_id": r["person_id"],
                "user_name": r["user_name"],
                "pain_rating": r["pain_rating"],
                "problem_text": r["problem_text"],
                "care_response": r["care_response"],
                "remedies": json.loads(r["remedies_json"]),
                "recorded_at": float(r["recorded_at"]),
            }
            for r in rows
        ]
