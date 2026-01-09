"""
Lecture Notes Plugin - Main FastAPI Application

Provides REST API for managing lecture recording sessions and generating
structured study notes from transcripts.
"""

import logging
import os
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Query, BackgroundTasks
from fastapi.responses import JSONResponse, PlainTextResponse

from models import (
    ClassSession,
    SessionStatus,
    CreateSessionRequest,
    CreateSessionResponse,
    SessionListResponse,
    SessionListItem,
    SessionDetailResponse,
    FinalizeSessionRequest,
    NotesResponse,
    ErrorResponse,
    LectureNotes,
)
from db import get_database, SessionDatabase
from processing import process_transcript_to_notes, generate_markdown_notes

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create FastAPI app
app = FastAPI(
    title="Lecture Notes Plugin",
    description="Omi plugin for recording lectures and generating structured study notes",
    version="1.0.0",
)

# Configuration from environment
AUDIO_RETENTION_DAYS = int(os.getenv("LECTURE_NOTES_AUDIO_RETENTION_DAYS", "7"))
TRANSCRIPT_RETENTION_DAYS = int(os.getenv("LECTURE_NOTES_TRANSCRIPT_RETENTION_DAYS", "30"))
AUDIO_UPLOAD_DIR = os.getenv("LECTURE_NOTES_AUDIO_DIR", "/tmp/lecture_audio")


# Dependency to get database
def get_db() -> SessionDatabase:
    """Get database instance."""
    return get_database()


# Authentication dependency - extracts user ID from request
# This follows Omi's pattern of using query parameter for uid
def get_current_user_uid(uid: str = Query(..., description="User ID from authentication")) -> str:
    """
    Extract user ID from request.

    In production with Omi's backend, this would use the same auth mechanism.
    The uid is passed as a query parameter after being validated by Omi's auth.

    SECURITY: The uid should NEVER be provided by the client directly.
    It must come from Omi's authentication system.
    """
    if not uid or len(uid) < 10:  # Basic validation
        raise HTTPException(status_code=401, detail="Invalid user ID")
    return uid


# ============================================================================
# SESSION ENDPOINTS
# ============================================================================

@app.post(
    "/sessions",
    response_model=CreateSessionResponse,
    responses={400: {"model": ErrorResponse}},
    tags=["Sessions"],
    summary="Create a new lecture session",
)
def create_session(
    request: CreateSessionRequest,
    uid: str = Depends(get_current_user_uid),
    db: SessionDatabase = Depends(get_db),
):
    """
    Create a new lecture recording session.

    The session starts in 'created' status. Audio can be uploaded and then
    the session finalized to trigger notes generation.
    """
    # Generate session ID
    session_id = str(uuid.uuid4())

    # Calculate retention timestamps
    retention_delete_at = datetime.utcnow() + timedelta(days=AUDIO_RETENTION_DAYS)
    transcript_delete_at = None
    if TRANSCRIPT_RETENTION_DAYS > 0:
        transcript_delete_at = datetime.utcnow() + timedelta(days=TRANSCRIPT_RETENTION_DAYS)

    # Create session object
    session = ClassSession(
        session_id=session_id,
        user_id=uid,
        title=request.title,
        subject=request.subject,
        status=SessionStatus.CREATED,
        created_at=datetime.utcnow(),
        retention_delete_at=retention_delete_at,
        transcript_delete_at=transcript_delete_at,
    )

    # Store in database
    created_session = db.create_session(session)

    logger.info(f"Created session {session_id} for user {uid[:8]}...")

    return CreateSessionResponse(
        session_id=created_session.session_id,
        status=created_session.status,
        created_at=created_session.created_at,
    )


@app.get(
    "/sessions",
    response_model=SessionListResponse,
    tags=["Sessions"],
    summary="List all sessions for the current user",
)
def list_sessions(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status: Optional[SessionStatus] = None,
    uid: str = Depends(get_current_user_uid),
    db: SessionDatabase = Depends(get_db),
):
    """
    List lecture sessions for the authenticated user.

    Supports pagination and optional status filtering.
    Sessions are returned in reverse chronological order.
    """
    sessions, total = db.list_sessions(uid, limit=limit, offset=offset, status=status)

    items = [
        SessionListItem(
            session_id=s.session_id,
            title=s.title,
            subject=s.subject,
            status=s.status,
            created_at=s.created_at,
            started_at=s.started_at,
            ended_at=s.ended_at,
            duration_seconds=s.duration_seconds,
            has_notes=s.notes_ref is not None,
        )
        for s in sessions
    ]

    return SessionListResponse(
        sessions=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@app.get(
    "/sessions/{session_id}",
    response_model=SessionDetailResponse,
    responses={404: {"model": ErrorResponse}},
    tags=["Sessions"],
    summary="Get session details",
)
def get_session(
    session_id: str,
    uid: str = Depends(get_current_user_uid),
    db: SessionDatabase = Depends(get_db),
):
    """
    Get detailed information about a specific session.

    Only returns sessions owned by the authenticated user.
    """
    session = db.get_session(uid, session_id)

    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    return SessionDetailResponse(
        session_id=session.session_id,
        title=session.title,
        subject=session.subject,
        status=session.status,
        created_at=session.created_at,
        started_at=session.started_at,
        ended_at=session.ended_at,
        duration_seconds=session.duration_seconds,
        has_transcript=session.transcript_ref is not None,
        has_notes=session.notes_ref is not None,
        error_message=session.error_message,
        retention_delete_at=session.retention_delete_at,
    )


@app.delete(
    "/sessions/{session_id}",
    responses={404: {"model": ErrorResponse}},
    tags=["Sessions"],
    summary="Delete a session and all associated data",
)
def delete_session(
    session_id: str,
    uid: str = Depends(get_current_user_uid),
    db: SessionDatabase = Depends(get_db),
):
    """
    Delete a session and all associated artifacts (audio, transcript, notes).

    This is permanent and cannot be undone.
    """
    deleted = db.delete_session(uid, session_id)

    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")

    logger.info(f"Deleted session {session_id} for user {uid[:8]}...")

    return JSONResponse(
        status_code=200,
        content={"message": "Session deleted successfully"}
    )


# ============================================================================
# AUDIO UPLOAD ENDPOINT
# ============================================================================

@app.post(
    "/sessions/{session_id}/audio",
    responses={404: {"model": ErrorResponse}, 400: {"model": ErrorResponse}},
    tags=["Sessions"],
    summary="Upload audio for a session",
)
async def upload_audio(
    session_id: str,
    audio: UploadFile = File(...),
    uid: str = Depends(get_current_user_uid),
    db: SessionDatabase = Depends(get_db),
):
    """
    Upload audio file for a lecture session.

    The audio will be stored temporarily and used for transcription.
    It will be automatically deleted after the retention period.
    """
    # Verify session exists and belongs to user
    session = db.get_session(uid, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if session.status not in [SessionStatus.CREATED, SessionStatus.RECORDING]:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot upload audio to session in {session.status} status"
        )

    # Validate file type
    allowed_types = {"audio/wav", "audio/mpeg", "audio/mp3", "audio/webm", "audio/ogg"}
    if audio.content_type and audio.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format: {audio.content_type}"
        )

    # Ensure upload directory exists
    os.makedirs(AUDIO_UPLOAD_DIR, exist_ok=True)

    # Generate unique filename
    ext = os.path.splitext(audio.filename)[1] if audio.filename else ".wav"
    audio_filename = f"{uid}_{session_id}{ext}"
    audio_path = os.path.join(AUDIO_UPLOAD_DIR, audio_filename)

    # Save file
    try:
        contents = await audio.read()
        with open(audio_path, "wb") as f:
            f.write(contents)
    except Exception as e:
        logger.error(f"Failed to save audio file: {e}")
        raise HTTPException(status_code=500, detail="Failed to save audio file")

    # Update session with audio reference and mark as recording
    db.store_audio_ref(uid, session_id, audio_path)
    db.update_session(uid, session_id, {
        "status": SessionStatus.RECORDING,
        "started_at": datetime.utcnow(),
    })

    logger.info(f"Audio uploaded for session {session_id}")

    return JSONResponse(
        status_code=200,
        content={
            "message": "Audio uploaded successfully",
            "audio_ref": audio_path,
        }
    )


# ============================================================================
# FINALIZE AND PROCESS ENDPOINT
# ============================================================================

@app.post(
    "/sessions/{session_id}/finalize",
    response_model=SessionDetailResponse,
    responses={404: {"model": ErrorResponse}, 400: {"model": ErrorResponse}},
    tags=["Sessions"],
    summary="Finalize session and trigger notes generation",
)
def finalize_session(
    session_id: str,
    request: FinalizeSessionRequest = None,
    background_tasks: BackgroundTasks = None,
    uid: str = Depends(get_current_user_uid),
    db: SessionDatabase = Depends(get_db),
):
    """
    Finalize a recording session and generate structured notes.

    If transcript_text is provided, uses that directly.
    Otherwise, expects audio to have been uploaded for transcription.

    Notes generation runs in the background. Poll the session status
    to check when processing is complete.
    """
    session = db.get_session(uid, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if session.status == SessionStatus.PROCESSING:
        raise HTTPException(status_code=400, detail="Session is already being processed")

    if session.status == SessionStatus.READY:
        raise HTTPException(status_code=400, detail="Session has already been processed")

    # Determine transcript source
    transcript_text = None
    if request and request.transcript_text:
        transcript_text = request.transcript_text
    else:
        # Check if we have stored transcript already (from Omi's STT)
        transcript_text = db.get_transcript(uid, session_id)

    if not transcript_text:
        raise HTTPException(
            status_code=400,
            detail="No transcript available. Provide transcript_text or ensure audio has been transcribed."
        )

    # Store transcript if provided
    if request and request.transcript_text:
        db.store_transcript(uid, session_id, transcript_text)

    # Update session status
    db.update_session(uid, session_id, {
        "status": SessionStatus.PROCESSING,
        "ended_at": datetime.utcnow(),
        "processing_started_at": datetime.utcnow(),
    })

    # Process in background if available, otherwise synchronously
    if background_tasks:
        background_tasks.add_task(
            _process_session_notes,
            db, uid, session_id, transcript_text, session.title, session.subject
        )
    else:
        _process_session_notes(db, uid, session_id, transcript_text, session.title, session.subject)

    # Return updated session
    session = db.get_session(uid, session_id)
    return SessionDetailResponse(
        session_id=session.session_id,
        title=session.title,
        subject=session.subject,
        status=session.status,
        created_at=session.created_at,
        started_at=session.started_at,
        ended_at=session.ended_at,
        duration_seconds=session.duration_seconds,
        has_transcript=session.transcript_ref is not None,
        has_notes=session.notes_ref is not None,
        error_message=session.error_message,
        retention_delete_at=session.retention_delete_at,
    )


def _process_session_notes(
    db: SessionDatabase,
    user_id: str,
    session_id: str,
    transcript: str,
    title: str,
    subject: str,
):
    """
    Background task to process transcript and generate notes.
    """
    try:
        logger.info(f"Processing notes for session {session_id}")

        # Generate notes using LLM
        notes = process_transcript_to_notes(
            transcript=transcript,
            title=title or "",
            subject=subject or "",
        )

        # Store notes
        db.store_notes(user_id, session_id, notes)

        # Calculate duration if we have timing
        session = db.get_session(user_id, session_id)
        duration = None
        if session and session.started_at and session.ended_at:
            duration = int((session.ended_at - session.started_at).total_seconds())

        # Update session as ready
        db.update_session(user_id, session_id, {
            "status": SessionStatus.READY,
            "processing_completed_at": datetime.utcnow(),
            "duration_seconds": duration,
        })

        logger.info(f"Notes generated successfully for session {session_id}")

    except Exception as e:
        logger.error(f"Failed to process notes for session {session_id}: {e}")

        # Mark session as failed
        db.update_session(user_id, session_id, {
            "status": SessionStatus.FAILED,
            "error_message": str(e),
            "processing_completed_at": datetime.utcnow(),
        })


# ============================================================================
# NOTES RETRIEVAL ENDPOINTS
# ============================================================================

@app.get(
    "/sessions/{session_id}/notes",
    response_model=NotesResponse,
    responses={404: {"model": ErrorResponse}},
    tags=["Notes"],
    summary="Get generated notes for a session",
)
def get_session_notes(
    session_id: str,
    uid: str = Depends(get_current_user_uid),
    db: SessionDatabase = Depends(get_db),
):
    """
    Retrieve the structured notes generated for a session.

    Returns 404 if notes haven't been generated yet.
    """
    session = db.get_session(uid, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if session.status == SessionStatus.PROCESSING:
        raise HTTPException(status_code=202, detail="Notes are still being generated")

    notes = db.get_notes(uid, session_id)
    if not notes:
        raise HTTPException(status_code=404, detail="Notes not available for this session")

    # Get transcript preview
    transcript = db.get_transcript(uid, session_id)
    preview = transcript[:500] if transcript else None

    return NotesResponse(
        session_id=session_id,
        title=session.title,
        subject=session.subject,
        notes=notes,
        transcript_preview=preview,
    )


@app.get(
    "/sessions/{session_id}/notes/markdown",
    response_class=PlainTextResponse,
    responses={404: {"model": ErrorResponse}},
    tags=["Notes"],
    summary="Get notes as Markdown",
)
def get_session_notes_markdown(
    session_id: str,
    uid: str = Depends(get_current_user_uid),
    db: SessionDatabase = Depends(get_db),
):
    """
    Get the generated notes formatted as Markdown.

    Useful for exporting or displaying in Markdown-compatible viewers.
    """
    session = db.get_session(uid, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    notes = db.get_notes(uid, session_id)
    if not notes:
        raise HTTPException(status_code=404, detail="Notes not available for this session")

    markdown = generate_markdown_notes(notes, session.title, session.subject)
    return PlainTextResponse(content=markdown, media_type="text/markdown")


# ============================================================================
# HEALTH AND STATUS ENDPOINTS
# ============================================================================

@app.get("/", tags=["Health"])
def root():
    """API root - returns basic info."""
    return {
        "plugin": "lecture-notes",
        "version": "1.0.0",
        "description": "Omi plugin for lecture recording and structured notes generation",
        "endpoints": {
            "sessions": "/sessions",
            "health": "/health",
        }
    }


@app.get("/health", tags=["Health"])
def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}


@app.get("/webhook/setup-status", tags=["Integration"])
def setup_status(uid: str = Depends(get_current_user_uid)):
    """
    Check if the plugin is properly set up for a user.

    Used by Omi to verify external integration setup is complete.
    """
    return {"is_setup_completed": True}


# ============================================================================
# TRANSCRIPT ENDPOINT (for Omi integration)
# ============================================================================

@app.post(
    "/sessions/{session_id}/transcript",
    responses={404: {"model": ErrorResponse}},
    tags=["Integration"],
    summary="Store transcript from Omi's STT",
)
def store_transcript(
    session_id: str,
    transcript_text: str = Query(..., description="Transcript text from STT"),
    uid: str = Depends(get_current_user_uid),
    db: SessionDatabase = Depends(get_db),
):
    """
    Store a transcript for a session.

    This endpoint allows Omi's transcription pipeline to push
    transcript data to the session.
    """
    session = db.get_session(uid, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    db.store_transcript(uid, session_id, transcript_text)

    return JSONResponse(
        status_code=200,
        content={"message": "Transcript stored successfully"}
    )
