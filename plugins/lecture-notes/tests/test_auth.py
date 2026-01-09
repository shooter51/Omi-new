"""
Authorization Tests for Lecture Notes Plugin

Tests that verify strict per-user data isolation:
- User A cannot access User B's sessions
- User A cannot list User B's sessions
- User A cannot get User B's notes
- User A cannot delete User B's sessions
"""

import pytest


class TestUserIsolation:
    """Test suite for user data isolation."""

    def test_user_a_cannot_list_user_b_sessions(
        self, client, user_a_id, user_b_id, sample_session_user_b
    ):
        """User A should not see User B's sessions in their list."""
        # User A lists their sessions
        response = client.get("/sessions", params={"uid": user_a_id})
        assert response.status_code == 200

        data = response.json()
        session_ids = [s["session_id"] for s in data["sessions"]]

        # User B's session should NOT be in User A's list
        assert sample_session_user_b.session_id not in session_ids

    def test_user_a_cannot_get_user_b_session(
        self, client, user_a_id, sample_session_user_b
    ):
        """User A should get 404 when trying to access User B's session."""
        response = client.get(
            f"/sessions/{sample_session_user_b.session_id}",
            params={"uid": user_a_id}
        )
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_user_a_cannot_get_user_b_notes(
        self, client, user_a_id, sample_session_user_b
    ):
        """User A should get 404 when trying to access User B's notes."""
        response = client.get(
            f"/sessions/{sample_session_user_b.session_id}/notes",
            params={"uid": user_a_id}
        )
        assert response.status_code == 404

    def test_user_a_cannot_delete_user_b_session(
        self, client, user_a_id, user_b_id, sample_session_user_b, temp_db
    ):
        """User A should get 404 when trying to delete User B's session."""
        response = client.delete(
            f"/sessions/{sample_session_user_b.session_id}",
            params={"uid": user_a_id}
        )
        assert response.status_code == 404

        # Verify User B's session still exists
        session = temp_db.get_session(user_b_id, sample_session_user_b.session_id)
        assert session is not None

    def test_user_a_cannot_finalize_user_b_session(
        self, client, user_a_id, user_b_id, temp_db
    ):
        """User A should not be able to finalize User B's session."""
        from models import ClassSession, SessionStatus
        from datetime import datetime

        # Create a session for User B in CREATED status
        session = ClassSession(
            session_id="session_b_finalize_test",
            user_id=user_b_id,
            title="Test Session",
            status=SessionStatus.CREATED,
            created_at=datetime.utcnow(),
        )
        temp_db.create_session(session)
        temp_db.store_transcript(user_b_id, session.session_id, "Test transcript")

        # User A tries to finalize
        response = client.post(
            f"/sessions/{session.session_id}/finalize",
            params={"uid": user_a_id},
            json={"transcript_text": "Injected transcript"}
        )
        assert response.status_code == 404

    def test_user_a_cannot_upload_audio_to_user_b_session(
        self, client, user_a_id, user_b_id, temp_db
    ):
        """User A should not be able to upload audio to User B's session."""
        from models import ClassSession, SessionStatus
        from datetime import datetime

        # Create a session for User B
        session = ClassSession(
            session_id="session_b_audio_test",
            user_id=user_b_id,
            title="Test Session",
            status=SessionStatus.CREATED,
            created_at=datetime.utcnow(),
        )
        temp_db.create_session(session)

        # User A tries to upload audio
        response = client.post(
            f"/sessions/{session.session_id}/audio",
            params={"uid": user_a_id},
            files={"audio": ("test.wav", b"fake audio data", "audio/wav")}
        )
        assert response.status_code == 404


class TestAuthenticationRequired:
    """Test that authentication is required for all endpoints."""

    def test_list_sessions_requires_uid(self, client):
        """List sessions should fail without uid."""
        response = client.get("/sessions")
        assert response.status_code == 422  # Validation error

    def test_get_session_requires_uid(self, client):
        """Get session should fail without uid."""
        response = client.get("/sessions/some-id")
        assert response.status_code == 422

    def test_create_session_requires_uid(self, client):
        """Create session should fail without uid."""
        response = client.post("/sessions", json={"title": "Test"})
        assert response.status_code == 422

    def test_delete_session_requires_uid(self, client):
        """Delete session should fail without uid."""
        response = client.delete("/sessions/some-id")
        assert response.status_code == 422

    def test_get_notes_requires_uid(self, client):
        """Get notes should fail without uid."""
        response = client.get("/sessions/some-id/notes")
        assert response.status_code == 422

    def test_invalid_uid_rejected(self, client):
        """Very short uid should be rejected."""
        response = client.get("/sessions", params={"uid": "short"})
        assert response.status_code == 401


class TestOwnershipVerification:
    """Test that ownership is verified at the database level."""

    def test_database_enforces_ownership_on_get(self, temp_db, user_a_id, user_b_id):
        """Database get_session should return None for wrong user."""
        from models import ClassSession, SessionStatus
        from datetime import datetime

        # Create session for User B
        session = ClassSession(
            session_id="db_test_session",
            user_id=user_b_id,
            title="User B's Session",
            status=SessionStatus.CREATED,
            created_at=datetime.utcnow(),
        )
        temp_db.create_session(session)

        # User A tries to get it from database directly
        result = temp_db.get_session(user_a_id, session.session_id)
        assert result is None

        # User B can get it
        result = temp_db.get_session(user_b_id, session.session_id)
        assert result is not None
        assert result.session_id == session.session_id

    def test_database_enforces_ownership_on_update(self, temp_db, user_a_id, user_b_id):
        """Database update_session should return None for wrong user."""
        from models import ClassSession, SessionStatus
        from datetime import datetime

        # Create session for User B
        session = ClassSession(
            session_id="db_update_test",
            user_id=user_b_id,
            title="Original Title",
            status=SessionStatus.CREATED,
            created_at=datetime.utcnow(),
        )
        temp_db.create_session(session)

        # User A tries to update
        result = temp_db.update_session(user_a_id, session.session_id, {"title": "Hacked!"})
        assert result is None

        # Verify title unchanged
        original = temp_db.get_session(user_b_id, session.session_id)
        assert original.title == "Original Title"

    def test_database_enforces_ownership_on_delete(self, temp_db, user_a_id, user_b_id):
        """Database delete_session should return False for wrong user."""
        from models import ClassSession, SessionStatus
        from datetime import datetime

        # Create session for User B
        session = ClassSession(
            session_id="db_delete_test",
            user_id=user_b_id,
            title="User B's Session",
            status=SessionStatus.CREATED,
            created_at=datetime.utcnow(),
        )
        temp_db.create_session(session)

        # User A tries to delete
        result = temp_db.delete_session(user_a_id, session.session_id)
        assert result is False

        # Verify still exists
        original = temp_db.get_session(user_b_id, session.session_id)
        assert original is not None

    def test_database_enforces_ownership_on_transcript(self, temp_db, user_a_id, user_b_id):
        """Database transcript operations should enforce ownership."""
        from models import ClassSession, SessionStatus
        from datetime import datetime

        # Create session for User B
        session = ClassSession(
            session_id="db_transcript_test",
            user_id=user_b_id,
            title="User B's Session",
            status=SessionStatus.CREATED,
            created_at=datetime.utcnow(),
        )
        temp_db.create_session(session)
        temp_db.store_transcript(user_b_id, session.session_id, "Secret transcript")

        # User A tries to get transcript
        result = temp_db.get_transcript(user_a_id, session.session_id)
        assert result is None

        # User B can get it
        result = temp_db.get_transcript(user_b_id, session.session_id)
        assert result == "Secret transcript"

    def test_database_enforces_ownership_on_notes(self, temp_db, user_a_id, user_b_id):
        """Database notes operations should enforce ownership."""
        from models import ClassSession, SessionStatus, LectureNotes
        from datetime import datetime

        # Create session for User B with notes
        session = ClassSession(
            session_id="db_notes_test",
            user_id=user_b_id,
            title="User B's Session",
            status=SessionStatus.READY,
            created_at=datetime.utcnow(),
        )
        temp_db.create_session(session)

        notes = LectureNotes(
            concise_summary=["Secret summary"],
            key_terms=[{"term": "Secret", "definition": "Private"}],
        )
        temp_db.store_notes(user_b_id, session.session_id, notes)

        # User A tries to get notes
        result = temp_db.get_notes(user_a_id, session.session_id)
        assert result is None

        # User B can get them
        result = temp_db.get_notes(user_b_id, session.session_id)
        assert result is not None
        assert "Secret summary" in result.concise_summary
