"""
Lecture Notes Plugin - Firestore Database Implementation

Production-ready storage using Google Cloud Firestore.
Follows Omi's existing patterns for user-scoped data.
"""

import os
from datetime import datetime
from typing import List, Optional, Tuple

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from models import ClassSession, SessionStatus, LectureNotes
from db import SessionDatabase


class FirestoreSessionDatabase(SessionDatabase):
    """Firestore implementation for production use."""

    def __init__(self):
        project_id = os.getenv("FIRESTORE_PROJECT")
        if project_id:
            self._db = firestore.Client(project=project_id)
        else:
            self._db = firestore.Client()

        # Collection names - follows Omi pattern of user-scoped data
        self.USERS_COLLECTION = "users"
        self.SESSIONS_SUBCOLLECTION = "lecture_sessions"
        self.TRANSCRIPTS_SUBCOLLECTION = "lecture_transcripts"
        self.NOTES_SUBCOLLECTION = "lecture_notes"

    def _get_user_sessions_ref(self, user_id: str):
        """Get reference to user's sessions collection."""
        return self._db.collection(self.USERS_COLLECTION).document(user_id).collection(self.SESSIONS_SUBCOLLECTION)

    def _get_transcripts_ref(self, user_id: str):
        """Get reference to user's transcripts collection."""
        return self._db.collection(self.USERS_COLLECTION).document(user_id).collection(self.TRANSCRIPTS_SUBCOLLECTION)

    def _get_notes_ref(self, user_id: str):
        """Get reference to user's notes collection."""
        return self._db.collection(self.USERS_COLLECTION).document(user_id).collection(self.NOTES_SUBCOLLECTION)

    def _doc_to_session(self, doc) -> ClassSession:
        """Convert Firestore document to ClassSession model."""
        data = doc.to_dict()
        return ClassSession(
            session_id=doc.id,
            user_id=data.get("user_id"),
            title=data.get("title"),
            subject=data.get("subject"),
            status=SessionStatus(data.get("status", "created")),
            created_at=data.get("created_at"),
            started_at=data.get("started_at"),
            ended_at=data.get("ended_at"),
            duration_seconds=data.get("duration_seconds"),
            transcript_ref=data.get("transcript_ref"),
            notes_ref=data.get("notes_ref"),
            audio_ref=data.get("audio_ref"),
            retention_delete_at=data.get("retention_delete_at"),
            transcript_delete_at=data.get("transcript_delete_at"),
            error_message=data.get("error_message"),
            processing_started_at=data.get("processing_started_at"),
            processing_completed_at=data.get("processing_completed_at"),
        )

    def _session_to_dict(self, session: ClassSession) -> dict:
        """Convert ClassSession to Firestore document dict."""
        return {
            "user_id": session.user_id,
            "title": session.title,
            "subject": session.subject,
            "status": session.status.value,
            "created_at": session.created_at,
            "started_at": session.started_at,
            "ended_at": session.ended_at,
            "duration_seconds": session.duration_seconds,
            "transcript_ref": session.transcript_ref,
            "notes_ref": session.notes_ref,
            "audio_ref": session.audio_ref,
            "retention_delete_at": session.retention_delete_at,
            "transcript_delete_at": session.transcript_delete_at,
            "error_message": session.error_message,
            "processing_started_at": session.processing_started_at,
            "processing_completed_at": session.processing_completed_at,
        }

    def create_session(self, session: ClassSession) -> ClassSession:
        """Create a new session."""
        sessions_ref = self._get_user_sessions_ref(session.user_id)
        doc_ref = sessions_ref.document(session.session_id)
        doc_ref.set(self._session_to_dict(session))
        return session

    def get_session(self, user_id: str, session_id: str) -> Optional[ClassSession]:
        """Get a session by ID, ensuring user ownership."""
        sessions_ref = self._get_user_sessions_ref(user_id)
        doc = sessions_ref.document(session_id).get()

        if not doc.exists:
            return None

        session = self._doc_to_session(doc)

        # Double-check user ownership (defense in depth)
        if session.user_id != user_id:
            return None

        return session

    def list_sessions(
        self,
        user_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[SessionStatus] = None
    ) -> Tuple[List[ClassSession], int]:
        """List sessions for a user with pagination."""
        sessions_ref = self._get_user_sessions_ref(user_id)

        # Build query
        query = sessions_ref

        if status:
            query = query.where(filter=FieldFilter("status", "==", status.value))

        # Order by created_at descending
        query = query.order_by("created_at", direction=firestore.Query.DESCENDING)

        # Get total count (Firestore doesn't have native count, so we need to fetch all IDs)
        # In production, consider using a counter document for efficiency
        all_docs = list(query.stream())
        total = len(all_docs)

        # Apply pagination
        paginated_docs = all_docs[offset:offset + limit]

        sessions = [self._doc_to_session(doc) for doc in paginated_docs]
        return sessions, total

    def update_session(self, user_id: str, session_id: str, updates: dict) -> Optional[ClassSession]:
        """Update session fields."""
        # First verify ownership
        existing = self.get_session(user_id, session_id)
        if not existing:
            return None

        # Convert enums to values for Firestore
        firestore_updates = {}
        for key, value in updates.items():
            if isinstance(value, SessionStatus):
                firestore_updates[key] = value.value
            else:
                firestore_updates[key] = value

        sessions_ref = self._get_user_sessions_ref(user_id)
        sessions_ref.document(session_id).update(firestore_updates)

        return self.get_session(user_id, session_id)

    def delete_session(self, user_id: str, session_id: str) -> bool:
        """Delete a session and all related data."""
        # Verify ownership first
        existing = self.get_session(user_id, session_id)
        if not existing:
            return False

        # Delete related data
        self._get_transcripts_ref(user_id).document(session_id).delete()
        self._get_notes_ref(user_id).document(session_id).delete()

        # Delete audio if it exists
        if existing.audio_ref:
            self._delete_audio_file(existing.audio_ref)

        # Delete session
        self._get_user_sessions_ref(user_id).document(session_id).delete()

        return True

    def store_transcript(self, user_id: str, session_id: str, transcript: str) -> str:
        """Store transcript text."""
        # Verify session exists and is owned by user
        session = self.get_session(user_id, session_id)
        if not session:
            raise ValueError(f"Session {session_id} not found for user")

        ref_id = f"transcript_{session_id}"

        # Store transcript
        transcripts_ref = self._get_transcripts_ref(user_id)
        transcripts_ref.document(session_id).set({
            "content": transcript,
            "created_at": datetime.utcnow(),
        })

        # Update session reference
        self._get_user_sessions_ref(user_id).document(session_id).update({
            "transcript_ref": ref_id
        })

        return ref_id

    def get_transcript(self, user_id: str, session_id: str) -> Optional[str]:
        """Get transcript text."""
        doc = self._get_transcripts_ref(user_id).document(session_id).get()
        if doc.exists:
            return doc.to_dict().get("content")
        return None

    def delete_transcript(self, user_id: str, session_id: str) -> bool:
        """Delete transcript."""
        self._get_transcripts_ref(user_id).document(session_id).delete()

        # Clear reference in session
        sessions_ref = self._get_user_sessions_ref(user_id)
        sessions_ref.document(session_id).update({
            "transcript_ref": None,
            "transcript_delete_at": None
        })

        return True

    def store_notes(self, user_id: str, session_id: str, notes: LectureNotes) -> str:
        """Store generated notes."""
        # Verify session exists and is owned by user
        session = self.get_session(user_id, session_id)
        if not session:
            raise ValueError(f"Session {session_id} not found for user")

        ref_id = f"notes_{session_id}"

        # Store notes as dict (Firestore handles nested objects)
        notes_ref = self._get_notes_ref(user_id)
        notes_ref.document(session_id).set({
            "content": notes.model_dump(),
            "created_at": datetime.utcnow(),
        })

        # Update session reference
        self._get_user_sessions_ref(user_id).document(session_id).update({
            "notes_ref": ref_id
        })

        return ref_id

    def get_notes(self, user_id: str, session_id: str) -> Optional[LectureNotes]:
        """Get stored notes."""
        doc = self._get_notes_ref(user_id).document(session_id).get()
        if doc.exists:
            data = doc.to_dict().get("content")
            if data:
                return LectureNotes.model_validate(data)
        return None

    def store_audio_ref(self, user_id: str, session_id: str, audio_path: str) -> str:
        """Store audio reference (path to GCS or local storage)."""
        # Verify session exists and is owned by user
        session = self.get_session(user_id, session_id)
        if not session:
            raise ValueError(f"Session {session_id} not found for user")

        ref_id = f"audio_{session_id}"

        # Update session with audio reference
        self._get_user_sessions_ref(user_id).document(session_id).update({
            "audio_ref": audio_path
        })

        return ref_id

    def get_audio_ref(self, user_id: str, session_id: str) -> Optional[str]:
        """Get audio reference path."""
        session = self.get_session(user_id, session_id)
        if session:
            return session.audio_ref
        return None

    def _delete_audio_file(self, audio_path: str):
        """Delete audio file from storage (GCS or local)."""
        if audio_path.startswith("gs://"):
            # Google Cloud Storage
            try:
                from google.cloud import storage
                # Parse GCS path
                path_parts = audio_path.replace("gs://", "").split("/", 1)
                bucket_name = path_parts[0]
                blob_name = path_parts[1] if len(path_parts) > 1 else ""

                storage_client = storage.Client()
                bucket = storage_client.bucket(bucket_name)
                blob = bucket.blob(blob_name)
                blob.delete()
            except Exception:
                pass  # Log but don't fail
        elif os.path.exists(audio_path):
            # Local file
            try:
                os.remove(audio_path)
            except OSError:
                pass

    def delete_audio(self, user_id: str, session_id: str) -> bool:
        """Delete audio reference and file."""
        session = self.get_session(user_id, session_id)
        if not session or not session.audio_ref:
            return False

        # Delete the actual file
        self._delete_audio_file(session.audio_ref)

        # Clear reference in session
        self._get_user_sessions_ref(user_id).document(session_id).update({
            "audio_ref": None,
            "retention_delete_at": None
        })

        return True

    def get_sessions_for_cleanup(
        self,
        audio_before: Optional[datetime] = None,
        transcript_before: Optional[datetime] = None
    ) -> List[Tuple[str, str, str]]:
        """
        Get sessions needing cleanup.

        Note: This is a cross-user query for the cleanup job.
        In production, consider using a separate collection for cleanup tracking
        to avoid full collection scans.
        """
        results = []

        # This requires querying across all users, which is expensive in Firestore
        # In production, use a collection group query or a separate cleanup queue

        # Get all users with lecture sessions
        users_ref = self._db.collection(self.USERS_COLLECTION)

        for user_doc in users_ref.stream():
            user_id = user_doc.id
            sessions_ref = self._get_user_sessions_ref(user_id)

            # Audio cleanup
            if audio_before:
                audio_query = sessions_ref.where(
                    filter=FieldFilter("retention_delete_at", "<=", audio_before)
                ).where(
                    filter=FieldFilter("audio_ref", "!=", None)
                )
                for doc in audio_query.stream():
                    results.append((user_id, doc.id, "audio"))

            # Transcript cleanup
            if transcript_before:
                transcript_query = sessions_ref.where(
                    filter=FieldFilter("transcript_delete_at", "<=", transcript_before)
                ).where(
                    filter=FieldFilter("transcript_ref", "!=", None)
                )
                for doc in transcript_query.stream():
                    results.append((user_id, doc.id, "transcript"))

        return results
