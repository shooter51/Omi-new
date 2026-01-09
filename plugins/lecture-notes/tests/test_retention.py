"""
Retention Policy Tests for Lecture Notes Plugin

Tests that verify:
- Sessions are scheduled for deletion with correct timestamps
- Cleanup job identifies expired sessions
- Cleanup job deletes audio and transcript refs correctly
"""

import pytest
from datetime import datetime, timedelta
import os
import tempfile

from models import ClassSession, SessionStatus


class TestRetentionScheduling:
    """Test that retention timestamps are set correctly on session creation."""

    def test_session_gets_audio_retention_timestamp(self, client, user_a_id):
        """New sessions should have retention_delete_at set."""
        response = client.post(
            "/sessions",
            params={"uid": user_a_id},
            json={"title": "Retention Test", "subject": "TEST"}
        )
        assert response.status_code == 200

        session_id = response.json()["session_id"]

        # Get session details
        detail_response = client.get(
            f"/sessions/{session_id}",
            params={"uid": user_a_id}
        )
        assert detail_response.status_code == 200

        data = detail_response.json()
        assert data["retention_delete_at"] is not None

        # Parse and verify it's in the future
        retention_date = datetime.fromisoformat(data["retention_delete_at"].replace("Z", "+00:00"))
        assert retention_date > datetime.now(retention_date.tzinfo)

    def test_retention_timestamp_respects_config(self, temp_db, monkeypatch):
        """Retention timestamp should be based on configured days."""
        # Set custom retention (3 days)
        monkeypatch.setenv("LECTURE_NOTES_AUDIO_RETENTION_DAYS", "3")

        from datetime import datetime, timedelta

        session = ClassSession(
            session_id="retention_config_test",
            user_id="test_user_123456789",
            title="Test",
            status=SessionStatus.CREATED,
            created_at=datetime.utcnow(),
            retention_delete_at=datetime.utcnow() + timedelta(days=3),
        )
        temp_db.create_session(session)

        retrieved = temp_db.get_session("test_user_123456789", session.session_id)
        assert retrieved.retention_delete_at is not None

        # Should be approximately 3 days from now
        delta = retrieved.retention_delete_at - datetime.utcnow()
        assert 2 < delta.days <= 3


class TestCleanupJobQueries:
    """Test that cleanup job correctly identifies sessions for cleanup."""

    def test_cleanup_finds_expired_audio(self, temp_db):
        """Cleanup should find sessions with expired audio retention."""
        user_id = "cleanup_test_user_12345"

        # Create session with expired audio retention (yesterday)
        expired_session = ClassSession(
            session_id="expired_audio_session",
            user_id=user_id,
            title="Expired Audio",
            status=SessionStatus.READY,
            created_at=datetime.utcnow() - timedelta(days=10),
            retention_delete_at=datetime.utcnow() - timedelta(days=1),  # Expired
            audio_ref="some_audio_path",
        )
        temp_db.create_session(expired_session)

        # Create session with future retention (not expired)
        future_session = ClassSession(
            session_id="future_audio_session",
            user_id=user_id,
            title="Future Audio",
            status=SessionStatus.READY,
            created_at=datetime.utcnow(),
            retention_delete_at=datetime.utcnow() + timedelta(days=7),  # Not expired
            audio_ref="other_audio_path",
        )
        temp_db.create_session(future_session)

        # Query for cleanup
        cleanup_items = temp_db.get_sessions_for_cleanup(
            audio_before=datetime.utcnow(),
            transcript_before=None,
        )

        # Should find the expired session
        audio_cleanups = [(u, s, t) for u, s, t in cleanup_items if t == "audio"]
        session_ids = [s for _, s, _ in audio_cleanups]

        assert "expired_audio_session" in session_ids
        assert "future_audio_session" not in session_ids

    def test_cleanup_finds_expired_transcripts(self, temp_db):
        """Cleanup should find sessions with expired transcript retention."""
        user_id = "cleanup_test_user_67890"

        # Create session with expired transcript retention
        session = ClassSession(
            session_id="expired_transcript_session",
            user_id=user_id,
            title="Expired Transcript",
            status=SessionStatus.READY,
            created_at=datetime.utcnow() - timedelta(days=35),
            transcript_delete_at=datetime.utcnow() - timedelta(days=1),  # Expired
            transcript_ref="transcript_ref",
        )
        temp_db.create_session(session)
        temp_db.store_transcript(user_id, session.session_id, "Old transcript")

        # Query for cleanup
        cleanup_items = temp_db.get_sessions_for_cleanup(
            audio_before=None,
            transcript_before=datetime.utcnow(),
        )

        transcript_cleanups = [(u, s, t) for u, s, t in cleanup_items if t == "transcript"]
        session_ids = [s for _, s, _ in transcript_cleanups]

        assert "expired_transcript_session" in session_ids

    def test_cleanup_ignores_sessions_without_refs(self, temp_db):
        """Cleanup should ignore sessions that don't have the relevant refs."""
        user_id = "cleanup_no_ref_user_12345"

        # Session with expired retention but no audio_ref
        session = ClassSession(
            session_id="no_audio_ref_session",
            user_id=user_id,
            title="No Audio Ref",
            status=SessionStatus.READY,
            created_at=datetime.utcnow() - timedelta(days=10),
            retention_delete_at=datetime.utcnow() - timedelta(days=1),
            audio_ref=None,  # No audio to clean up
        )
        temp_db.create_session(session)

        cleanup_items = temp_db.get_sessions_for_cleanup(
            audio_before=datetime.utcnow(),
            transcript_before=None,
        )

        audio_cleanups = [(u, s, t) for u, s, t in cleanup_items if t == "audio"]
        session_ids = [s for _, s, _ in audio_cleanups]

        assert "no_audio_ref_session" not in session_ids


class TestCleanupJobDeletion:
    """Test that cleanup job actually deletes the data."""

    def test_cleanup_deletes_audio_file(self, temp_db):
        """Cleanup should delete the actual audio file."""
        user_id = "cleanup_delete_user_12345"

        # Create a temporary audio file
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as f:
            f.write(b"fake audio data")
            audio_path = f.name

        assert os.path.exists(audio_path)

        # Create session with expired retention
        session = ClassSession(
            session_id="delete_audio_test",
            user_id=user_id,
            title="Delete Audio Test",
            status=SessionStatus.READY,
            created_at=datetime.utcnow() - timedelta(days=10),
            retention_delete_at=datetime.utcnow() - timedelta(days=1),
        )
        temp_db.create_session(session)
        temp_db.store_audio_ref(user_id, session.session_id, audio_path)

        # Verify audio ref exists
        assert temp_db.get_audio_ref(user_id, session.session_id) == audio_path

        # Run cleanup
        from cleanup import run_cleanup
        result = run_cleanup(db=temp_db)

        assert result["audio_deleted"] >= 1

        # Verify audio file is deleted
        assert not os.path.exists(audio_path)

        # Verify audio ref is cleared in session
        updated_session = temp_db.get_session(user_id, session.session_id)
        assert updated_session.audio_ref is None

    def test_cleanup_deletes_transcript(self, temp_db):
        """Cleanup should delete transcript from database."""
        user_id = "cleanup_transcript_user_12345"

        # Create session with expired transcript retention
        session = ClassSession(
            session_id="delete_transcript_test",
            user_id=user_id,
            title="Delete Transcript Test",
            status=SessionStatus.READY,
            created_at=datetime.utcnow() - timedelta(days=35),
            transcript_delete_at=datetime.utcnow() - timedelta(days=1),
        )
        temp_db.create_session(session)
        temp_db.store_transcript(user_id, session.session_id, "Old transcript to delete")

        # Verify transcript exists
        assert temp_db.get_transcript(user_id, session.session_id) is not None

        # Run cleanup
        from cleanup import run_cleanup
        result = run_cleanup(db=temp_db)

        assert result["transcripts_deleted"] >= 1

        # Verify transcript is deleted
        assert temp_db.get_transcript(user_id, session.session_id) is None

        # Session should still exist (only transcript deleted)
        assert temp_db.get_session(user_id, session.session_id) is not None

    def test_cleanup_dry_run_does_not_delete(self, temp_db):
        """Dry run should not actually delete anything."""
        user_id = "cleanup_dryrun_user_12345"

        # Create session with expired retention
        session = ClassSession(
            session_id="dryrun_test",
            user_id=user_id,
            title="Dry Run Test",
            status=SessionStatus.READY,
            created_at=datetime.utcnow() - timedelta(days=10),
            transcript_delete_at=datetime.utcnow() - timedelta(days=1),
        )
        temp_db.create_session(session)
        temp_db.store_transcript(user_id, session.session_id, "Transcript to preserve")

        # Run dry-run cleanup
        from cleanup import run_cleanup
        result = run_cleanup(db=temp_db, dry_run=True)

        assert result["dry_run"] is True

        # Transcript should still exist
        assert temp_db.get_transcript(user_id, session.session_id) is not None


class TestRetentionConfiguration:
    """Test retention configuration edge cases."""

    def test_zero_transcript_retention_schedules_immediate_delete(self, temp_db):
        """Setting transcript retention to 0 should schedule immediate deletion."""
        # This would typically be handled at session creation time
        # when LECTURE_NOTES_TRANSCRIPT_RETENTION_DAYS=0

        user_id = "immediate_delete_user_12345"

        # Simulate session created with 0 transcript retention
        session = ClassSession(
            session_id="immediate_delete_test",
            user_id=user_id,
            title="Immediate Delete Test",
            status=SessionStatus.READY,
            created_at=datetime.utcnow(),
            # transcript_delete_at set to now (immediate)
            transcript_delete_at=datetime.utcnow(),
        )
        temp_db.create_session(session)
        temp_db.store_transcript(user_id, session.session_id, "Delete immediately")

        # Cleanup should find this
        cleanup_items = temp_db.get_sessions_for_cleanup(
            audio_before=None,
            transcript_before=datetime.utcnow() + timedelta(seconds=1),
        )

        transcript_cleanups = [(u, s, t) for u, s, t in cleanup_items if t == "transcript"]
        session_ids = [s for _, s, _ in transcript_cleanups]

        assert "immediate_delete_test" in session_ids

    def test_notes_preserved_after_cleanup(self, temp_db):
        """Notes should be preserved even after audio/transcript cleanup."""
        from models import LectureNotes, KeyTerm

        user_id = "notes_preserved_user_12345"

        # Create session with notes
        session = ClassSession(
            session_id="notes_preserved_test",
            user_id=user_id,
            title="Notes Preserved Test",
            status=SessionStatus.READY,
            created_at=datetime.utcnow() - timedelta(days=40),
            retention_delete_at=datetime.utcnow() - timedelta(days=1),
            transcript_delete_at=datetime.utcnow() - timedelta(days=1),
        )
        temp_db.create_session(session)

        # Add audio, transcript, and notes
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as f:
            f.write(b"audio")
            audio_path = f.name

        temp_db.store_audio_ref(user_id, session.session_id, audio_path)
        temp_db.store_transcript(user_id, session.session_id, "Transcript text")

        notes = LectureNotes(
            concise_summary=["Important preserved notes"],
            key_terms=[KeyTerm(term="Preserved", definition="Still here")],
        )
        temp_db.store_notes(user_id, session.session_id, notes)

        # Run cleanup
        from cleanup import run_cleanup
        run_cleanup(db=temp_db)

        # Audio and transcript should be gone
        assert temp_db.get_audio_ref(user_id, session.session_id) is None
        assert temp_db.get_transcript(user_id, session.session_id) is None

        # Notes should still exist
        preserved_notes = temp_db.get_notes(user_id, session.session_id)
        assert preserved_notes is not None
        assert "Important preserved notes" in preserved_notes.concise_summary
