"""
Lecture Notes Plugin - Database Layer

Provides storage operations for lecture sessions and notes.
Supports both Firestore (production) and SQLite (development/testing).
"""

import json
import os
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import List, Optional, Tuple
from contextlib import contextmanager

from models import ClassSession, SessionStatus, LectureNotes


class SessionDatabase(ABC):
    """Abstract base class for session storage."""

    @abstractmethod
    def create_session(self, session: ClassSession) -> ClassSession:
        """Create a new session. Returns the created session."""
        pass

    @abstractmethod
    def get_session(self, user_id: str, session_id: str) -> Optional[ClassSession]:
        """Get a session by ID. Returns None if not found or not owned by user."""
        pass

    @abstractmethod
    def list_sessions(
        self,
        user_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[SessionStatus] = None
    ) -> Tuple[List[ClassSession], int]:
        """List sessions for a user. Returns (sessions, total_count)."""
        pass

    @abstractmethod
    def update_session(self, user_id: str, session_id: str, updates: dict) -> Optional[ClassSession]:
        """Update session fields. Returns updated session or None if not found."""
        pass

    @abstractmethod
    def delete_session(self, user_id: str, session_id: str) -> bool:
        """Delete a session. Returns True if deleted, False if not found."""
        pass

    @abstractmethod
    def store_transcript(self, user_id: str, session_id: str, transcript: str) -> str:
        """Store transcript text. Returns reference ID."""
        pass

    @abstractmethod
    def get_transcript(self, user_id: str, session_id: str) -> Optional[str]:
        """Get transcript text. Returns None if not found."""
        pass

    @abstractmethod
    def delete_transcript(self, user_id: str, session_id: str) -> bool:
        """Delete transcript. Returns True if deleted."""
        pass

    @abstractmethod
    def store_notes(self, user_id: str, session_id: str, notes: LectureNotes) -> str:
        """Store generated notes. Returns reference ID."""
        pass

    @abstractmethod
    def get_notes(self, user_id: str, session_id: str) -> Optional[LectureNotes]:
        """Get stored notes. Returns None if not found."""
        pass

    @abstractmethod
    def store_audio_ref(self, user_id: str, session_id: str, audio_path: str) -> str:
        """Store audio reference. Returns reference ID."""
        pass

    @abstractmethod
    def get_audio_ref(self, user_id: str, session_id: str) -> Optional[str]:
        """Get audio reference path. Returns None if not found."""
        pass

    @abstractmethod
    def delete_audio(self, user_id: str, session_id: str) -> bool:
        """Delete audio reference and file. Returns True if deleted."""
        pass

    @abstractmethod
    def get_sessions_for_cleanup(
        self,
        audio_before: Optional[datetime] = None,
        transcript_before: Optional[datetime] = None
    ) -> List[Tuple[str, str, str]]:
        """
        Get sessions needing cleanup.
        Returns list of (user_id, session_id, cleanup_type) where cleanup_type is 'audio' or 'transcript'.
        """
        pass


class SQLiteSessionDatabase(SessionDatabase):
    """SQLite implementation for development and testing."""

    def __init__(self, db_path: str = "lecture_notes.db"):
        self.db_path = db_path
        self._init_db()

    @contextmanager
    def _get_connection(self):
        """Get a database connection with row factory."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self):
        """Initialize database schema."""
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Sessions table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    subject TEXT,
                    status TEXT NOT NULL DEFAULT 'created',
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    ended_at TEXT,
                    duration_seconds INTEGER,
                    transcript_ref TEXT,
                    notes_ref TEXT,
                    audio_ref TEXT,
                    retention_delete_at TEXT,
                    transcript_delete_at TEXT,
                    error_message TEXT,
                    processing_started_at TEXT,
                    processing_completed_at TEXT
                )
            """)

            # Index for user queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id)
            """)

            # Index for cleanup queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_sessions_retention ON sessions(retention_delete_at)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_sessions_transcript_retention ON sessions(transcript_delete_at)
            """)

            # Transcripts table (separate for flexibility)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS transcripts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, session_id)
                )
            """)

            # Notes table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, session_id)
                )
            """)

            # Audio references table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS audio_refs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    audio_path TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, session_id)
                )
            """)

            conn.commit()

    def _row_to_session(self, row: sqlite3.Row) -> ClassSession:
        """Convert database row to ClassSession model."""
        return ClassSession(
            session_id=row["session_id"],
            user_id=row["user_id"],
            title=row["title"],
            subject=row["subject"],
            status=SessionStatus(row["status"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            started_at=datetime.fromisoformat(row["started_at"]) if row["started_at"] else None,
            ended_at=datetime.fromisoformat(row["ended_at"]) if row["ended_at"] else None,
            duration_seconds=row["duration_seconds"],
            transcript_ref=row["transcript_ref"],
            notes_ref=row["notes_ref"],
            audio_ref=row["audio_ref"],
            retention_delete_at=datetime.fromisoformat(row["retention_delete_at"]) if row["retention_delete_at"] else None,
            transcript_delete_at=datetime.fromisoformat(row["transcript_delete_at"]) if row["transcript_delete_at"] else None,
            error_message=row["error_message"],
            processing_started_at=datetime.fromisoformat(row["processing_started_at"]) if row["processing_started_at"] else None,
            processing_completed_at=datetime.fromisoformat(row["processing_completed_at"]) if row["processing_completed_at"] else None,
        )

    def create_session(self, session: ClassSession) -> ClassSession:
        """Create a new session."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO sessions (
                    session_id, user_id, title, subject, status, created_at,
                    started_at, ended_at, duration_seconds, transcript_ref,
                    notes_ref, audio_ref, retention_delete_at, transcript_delete_at,
                    error_message, processing_started_at, processing_completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                session.session_id,
                session.user_id,
                session.title,
                session.subject,
                session.status.value,
                session.created_at.isoformat(),
                session.started_at.isoformat() if session.started_at else None,
                session.ended_at.isoformat() if session.ended_at else None,
                session.duration_seconds,
                session.transcript_ref,
                session.notes_ref,
                session.audio_ref,
                session.retention_delete_at.isoformat() if session.retention_delete_at else None,
                session.transcript_delete_at.isoformat() if session.transcript_delete_at else None,
                session.error_message,
                session.processing_started_at.isoformat() if session.processing_started_at else None,
                session.processing_completed_at.isoformat() if session.processing_completed_at else None,
            ))
            conn.commit()
            return session

    def get_session(self, user_id: str, session_id: str) -> Optional[ClassSession]:
        """Get a session by ID, ensuring user ownership."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM sessions WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            row = cursor.fetchone()
            return self._row_to_session(row) if row else None

    def list_sessions(
        self,
        user_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[SessionStatus] = None
    ) -> Tuple[List[ClassSession], int]:
        """List sessions for a user with pagination."""
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Build query with optional status filter
            base_query = "FROM sessions WHERE user_id = ?"
            params = [user_id]

            if status:
                base_query += " AND status = ?"
                params.append(status.value)

            # Get total count
            cursor.execute(f"SELECT COUNT(*) {base_query}", params)
            total = cursor.fetchone()[0]

            # Get paginated results
            cursor.execute(
                f"SELECT * {base_query} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                params + [limit, offset]
            )
            rows = cursor.fetchall()

            sessions = [self._row_to_session(row) for row in rows]
            return sessions, total

    def update_session(self, user_id: str, session_id: str, updates: dict) -> Optional[ClassSession]:
        """Update session fields."""
        # First verify ownership
        existing = self.get_session(user_id, session_id)
        if not existing:
            return None

        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Build SET clause dynamically
            set_clauses = []
            values = []
            for key, value in updates.items():
                set_clauses.append(f"{key} = ?")
                # Convert datetime objects to ISO format
                if isinstance(value, datetime):
                    values.append(value.isoformat())
                elif isinstance(value, SessionStatus):
                    values.append(value.value)
                else:
                    values.append(value)

            if not set_clauses:
                return existing

            query = f"UPDATE sessions SET {', '.join(set_clauses)} WHERE session_id = ? AND user_id = ?"
            values.extend([session_id, user_id])

            cursor.execute(query, values)
            conn.commit()

            return self.get_session(user_id, session_id)

    def delete_session(self, user_id: str, session_id: str) -> bool:
        """Delete a session and all related data."""
        # Verify ownership first
        existing = self.get_session(user_id, session_id)
        if not existing:
            return False

        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Delete related data
            cursor.execute(
                "DELETE FROM transcripts WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            cursor.execute(
                "DELETE FROM notes WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            cursor.execute(
                "DELETE FROM audio_refs WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )

            # Delete session
            cursor.execute(
                "DELETE FROM sessions WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            conn.commit()

            return True

    def store_transcript(self, user_id: str, session_id: str, transcript: str) -> str:
        """Store transcript text."""
        # Verify session exists and is owned by user
        session = self.get_session(user_id, session_id)
        if not session:
            raise ValueError(f"Session {session_id} not found for user")

        ref_id = f"transcript_{session_id}"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO transcripts (user_id, session_id, content, created_at)
                VALUES (?, ?, ?, ?)
            """, (user_id, session_id, transcript, datetime.utcnow().isoformat()))

            # Update session reference
            cursor.execute(
                "UPDATE sessions SET transcript_ref = ? WHERE session_id = ? AND user_id = ?",
                (ref_id, session_id, user_id)
            )
            conn.commit()

        return ref_id

    def get_transcript(self, user_id: str, session_id: str) -> Optional[str]:
        """Get transcript text."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT content FROM transcripts WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            row = cursor.fetchone()
            return row["content"] if row else None

    def delete_transcript(self, user_id: str, session_id: str) -> bool:
        """Delete transcript."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM transcripts WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            # Clear reference in session
            cursor.execute(
                "UPDATE sessions SET transcript_ref = NULL, transcript_delete_at = NULL WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            conn.commit()
            return cursor.rowcount > 0

    def store_notes(self, user_id: str, session_id: str, notes: LectureNotes) -> str:
        """Store generated notes."""
        # Verify session exists and is owned by user
        session = self.get_session(user_id, session_id)
        if not session:
            raise ValueError(f"Session {session_id} not found for user")

        ref_id = f"notes_{session_id}"
        notes_json = notes.model_dump_json()

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO notes (user_id, session_id, content, created_at)
                VALUES (?, ?, ?, ?)
            """, (user_id, session_id, notes_json, datetime.utcnow().isoformat()))

            # Update session reference
            cursor.execute(
                "UPDATE sessions SET notes_ref = ? WHERE session_id = ? AND user_id = ?",
                (ref_id, session_id, user_id)
            )
            conn.commit()

        return ref_id

    def get_notes(self, user_id: str, session_id: str) -> Optional[LectureNotes]:
        """Get stored notes."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT content FROM notes WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            row = cursor.fetchone()
            if row:
                return LectureNotes.model_validate_json(row["content"])
            return None

    def store_audio_ref(self, user_id: str, session_id: str, audio_path: str) -> str:
        """Store audio reference."""
        # Verify session exists and is owned by user
        session = self.get_session(user_id, session_id)
        if not session:
            raise ValueError(f"Session {session_id} not found for user")

        ref_id = f"audio_{session_id}"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO audio_refs (user_id, session_id, audio_path, created_at)
                VALUES (?, ?, ?, ?)
            """, (user_id, session_id, audio_path, datetime.utcnow().isoformat()))

            # Update session reference
            cursor.execute(
                "UPDATE sessions SET audio_ref = ? WHERE session_id = ? AND user_id = ?",
                (ref_id, session_id, user_id)
            )
            conn.commit()

        return ref_id

    def get_audio_ref(self, user_id: str, session_id: str) -> Optional[str]:
        """Get audio reference path."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT audio_path FROM audio_refs WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            row = cursor.fetchone()
            return row["audio_path"] if row else None

    def delete_audio(self, user_id: str, session_id: str) -> bool:
        """Delete audio reference."""
        # Get the audio path first
        audio_path = self.get_audio_ref(user_id, session_id)

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM audio_refs WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            # Clear reference in session
            cursor.execute(
                "UPDATE sessions SET audio_ref = NULL, retention_delete_at = NULL WHERE session_id = ? AND user_id = ?",
                (session_id, user_id)
            )
            conn.commit()

        # Delete actual file if it exists locally
        if audio_path and os.path.exists(audio_path):
            try:
                os.remove(audio_path)
            except OSError:
                pass  # Log but don't fail

        return True

    def get_sessions_for_cleanup(
        self,
        audio_before: Optional[datetime] = None,
        transcript_before: Optional[datetime] = None
    ) -> List[Tuple[str, str, str]]:
        """Get sessions needing cleanup."""
        results = []

        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Audio cleanup
            if audio_before:
                cursor.execute("""
                    SELECT user_id, session_id FROM sessions
                    WHERE retention_delete_at IS NOT NULL
                    AND retention_delete_at <= ?
                    AND audio_ref IS NOT NULL
                """, (audio_before.isoformat(),))
                for row in cursor.fetchall():
                    results.append((row["user_id"], row["session_id"], "audio"))

            # Transcript cleanup
            if transcript_before:
                cursor.execute("""
                    SELECT user_id, session_id FROM sessions
                    WHERE transcript_delete_at IS NOT NULL
                    AND transcript_delete_at <= ?
                    AND transcript_ref IS NOT NULL
                """, (transcript_before.isoformat(),))
                for row in cursor.fetchall():
                    results.append((row["user_id"], row["session_id"], "transcript"))

        return results


# Factory function to get database instance
def get_database() -> SessionDatabase:
    """
    Get the appropriate database instance based on environment.

    In production (when FIRESTORE_PROJECT is set), uses Firestore.
    Otherwise, uses SQLite for development/testing.
    """
    # Check for Firestore configuration
    if os.getenv("FIRESTORE_PROJECT"):
        # Import and return Firestore implementation
        # This is done lazily to avoid import errors when Firestore deps aren't installed
        from db_firestore import FirestoreSessionDatabase
        return FirestoreSessionDatabase()
    else:
        # Use SQLite for local development
        db_path = os.getenv("LECTURE_NOTES_DB_PATH", "lecture_notes.db")
        return SQLiteSessionDatabase(db_path)
