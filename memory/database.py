"""SQLite database layer for users, sensor_logs, and care_sessions."""

from __future__ import annotations

import json
import math
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class UserRow:
    id: str
    name: str
    face_embedding: list[float] | None
    voice_signature: list[float] | None
    comfort_style: str
    created_at: float
    last_seen: float


@dataclass(slots=True)
class SensorLogRow:
    id: int
    user_id: str | None
    source: str
    metric_name: str
    value: float
    is_anomaly: bool
    recorded_at: float


@dataclass(slots=True)
class CareSessionRow:
    id: str
    user_id: str
    trigger_type: str
    summary: str
    lollipop_offered: bool
    pain_rating: int | None
    satisfaction_rating: int | None
    satisfied_confirmed: bool
    ended_at: float | None


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na > 0 and nb > 0 else 0.0


class MemoryStore:
    """SQLite persistent memory for people, sensor logs, and care sessions."""

    def __init__(self, db_path: str | Path = "data/hugo_spine.db") -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_tables()

    def _init_tables(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    face_embedding TEXT,
                    voice_signature TEXT,
                    comfort_style TEXT NOT NULL DEFAULT 'lollipop',
                    created_at REAL NOT NULL,
                    last_seen REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sensor_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT,
                    source TEXT NOT NULL,
                    metric_name TEXT NOT NULL,
                    value REAL NOT NULL,
                    is_anomaly INTEGER NOT NULL DEFAULT 0,
                    recorded_at REAL NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (id)
                );

                CREATE TABLE IF NOT EXISTS care_sessions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    trigger_type TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    lollipop_offered INTEGER NOT NULL DEFAULT 0,
                    pain_rating INTEGER,
                    satisfaction_rating INTEGER,
                    satisfied_confirmed INTEGER NOT NULL DEFAULT 0,
                    ended_at REAL,
                    FOREIGN KEY (user_id) REFERENCES users (id)
                );
                """
            )

    def close(self) -> None:
        self._conn.close()

    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> UserRow:
        return UserRow(
            id=row["id"],
            name=row["name"],
            face_embedding=json.loads(row["face_embedding"]) if row["face_embedding"] else None,
            voice_signature=json.loads(row["voice_signature"]) if row["voice_signature"] else None,
            comfort_style=row["comfort_style"],
            created_at=float(row["created_at"]),
            last_seen=float(row["last_seen"]),
        )

    def create_user(
        self,
        name: str,
        *,
        face_embedding: list[float] | None = None,
        voice_signature: list[float] | None = None,
        comfort_style: str = "lollipop",
    ) -> UserRow:
        now = time.time()
        user = UserRow(
            id=f"usr_{uuid.uuid4().hex[:10]}",
            name=name.strip(),
            face_embedding=face_embedding,
            voice_signature=voice_signature,
            comfort_style=comfort_style,
            created_at=now,
            last_seen=now,
        )
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO users (id, name, face_embedding, voice_signature, comfort_style, created_at, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user.id,
                    user.name,
                    json.dumps(user.face_embedding) if user.face_embedding else None,
                    json.dumps(user.voice_signature) if user.voice_signature else None,
                    user.comfort_style,
                    user.created_at,
                    user.last_seen,
                ),
            )
        return user

    def lookup_user(
        self,
        *,
        user_id: str | None = None,
        name: str | None = None,
        face_embedding: list[float] | None = None,
        voice_signature: list[float] | None = None,
        threshold: float = 0.85,
    ) -> UserRow | None:
        if user_id:
            row = self._conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row:
                return self._row_to_user(row)

        if name:
            row = self._conn.execute(
                "SELECT * FROM users WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))",
                (name,),
            ).fetchone()
            if row:
                return self._row_to_user(row)

        rows = self._conn.execute("SELECT * FROM users").fetchall()
        users = [self._row_to_user(r) for r in rows]

        if face_embedding:
            best_u, best_s = None, 0.0
            for u in users:
                if u.face_embedding:
                    s = _cosine_similarity(face_embedding, u.face_embedding)
                    if s > best_s:
                        best_u, best_s = u, s
            if best_u and best_s >= threshold:
                return best_u

        if voice_signature:
            best_u, best_s = None, 0.0
            for u in users:
                if u.voice_signature:
                    s = _cosine_similarity(voice_signature, u.voice_signature)
                    if s > best_s:
                        best_u, best_s = u, s
            if best_u and best_s >= threshold:
                return best_u

        return None

    def touch_last_seen(self, user_id: str) -> None:
        with self._conn:
            self._conn.execute("UPDATE users SET last_seen = ? WHERE id = ?", (time.time(), user_id))

    def log_sensor(
        self,
        *,
        user_id: str | None,
        source: str,
        metric_name: str,
        value: float,
        is_anomaly: bool = False,
    ) -> int:
        now = time.time()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO sensor_logs (user_id, source, metric_name, value, is_anomaly, recorded_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, source, metric_name, float(value), 1 if is_anomaly else 0, now),
            )
            return int(cur.lastrowid)

    def get_sensor_logs(self, *, user_id: str | None = None, limit: int = 20) -> list[SensorLogRow]:
        if user_id:
            rows = self._conn.execute(
                "SELECT * FROM sensor_logs WHERE user_id = ? ORDER BY recorded_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM sensor_logs ORDER BY recorded_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            SensorLogRow(
                id=int(r["id"]),
                user_id=r["user_id"],
                source=r["source"],
                metric_name=r["metric_name"],
                value=float(r["value"]),
                is_anomaly=bool(r["is_anomaly"]),
                recorded_at=float(r["recorded_at"]),
            )
            for r in rows
        ]

    def start_care_session(self, user_id: str, trigger_type: str) -> CareSessionRow:
        sess = CareSessionRow(
            id=f"sess_{uuid.uuid4().hex[:10]}",
            user_id=user_id,
            trigger_type=trigger_type,
            summary="",
            lollipop_offered=False,
            pain_rating=None,
            satisfaction_rating=None,
            satisfied_confirmed=False,
            ended_at=None,
        )
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO care_sessions
                    (id, user_id, trigger_type, summary, lollipop_offered, pain_rating, satisfaction_rating, satisfied_confirmed, ended_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (sess.id, sess.user_id, sess.trigger_type, "", 0, None, None, 0, None),
            )
        return sess

    def save_care_session(self, session: CareSessionRow) -> None:
        with self._conn:
            self._conn.execute(
                """
                UPDATE care_sessions
                SET summary = ?, lollipop_offered = ?, pain_rating = ?, satisfaction_rating = ?,
                    satisfied_confirmed = ?, ended_at = ?
                WHERE id = ?
                """,
                (
                    session.summary,
                    1 if session.lollipop_offered else 0,
                    session.pain_rating,
                    session.satisfaction_rating,
                    1 if session.satisfied_confirmed else 0,
                    session.ended_at,
                    session.id,
                ),
            )

    def get_user_sessions(self, user_id: str, limit: int = 5) -> list[CareSessionRow]:
        rows = self._conn.execute(
            "SELECT * FROM care_sessions WHERE user_id = ? ORDER BY rowid DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [
            CareSessionRow(
                id=r["id"],
                user_id=r["user_id"],
                trigger_type=r["trigger_type"],
                summary=r["summary"],
                lollipop_offered=bool(r["lollipop_offered"]),
                pain_rating=r["pain_rating"],
                satisfaction_rating=r["satisfaction_rating"],
                satisfied_confirmed=bool(r["satisfied_confirmed"]),
                ended_at=r["ended_at"],
            )
            for r in rows
        ]
