"""
Lecture Notes Plugin - Data Models

Pydantic models for session management and notes generation.
"""

from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class SessionStatus(str, Enum):
    """Status states for a lecture session."""
    CREATED = "created"
    RECORDING = "recording"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class KeyTerm(BaseModel):
    """A key term with its definition extracted from the lecture."""
    term: str = Field(..., description="The key term or concept")
    definition: str = Field(..., description="Definition or explanation of the term")


class HomeworkItem(BaseModel):
    """A homework assignment or deadline mentioned in the lecture."""
    item: str = Field(..., description="Description of the assignment or task")
    due_date: Optional[str] = Field(None, description="Due date if mentioned")


class TestHint(BaseModel):
    """Information about what might be on an exam."""
    topic: str = Field(..., description="Topic likely to appear on exam")
    context: Optional[str] = Field(None, description="Additional context from instructor")


class ReviewQuestion(BaseModel):
    """A study question generated from lecture content."""
    question: str = Field(..., description="Review question for studying")
    answer_hint: Optional[str] = Field(None, description="Brief hint toward the answer")


class Flashcard(BaseModel):
    """A study flashcard with front and back content."""
    front: str = Field(..., description="Question or term on front of card")
    back: str = Field(..., description="Answer or definition on back of card")


class StructuredHeading(BaseModel):
    """A section heading with associated bullet points."""
    heading: str = Field(..., description="Section heading")
    bullets: List[str] = Field(default_factory=list, description="Bullet points under this heading")


class LectureNotes(BaseModel):
    """Complete structured notes output from a lecture session."""
    structured_notes: List[StructuredHeading] = Field(
        default_factory=list,
        description="Hierarchical notes with headings and bullets"
    )
    concise_summary: List[str] = Field(
        default_factory=list,
        description="Summary in 12 or fewer bullet points"
    )
    key_terms: List[KeyTerm] = Field(
        default_factory=list,
        description="Important terms and definitions"
    )
    homework_and_deadlines: List[HomeworkItem] = Field(
        default_factory=list,
        description="Assignments and deadlines mentioned"
    )
    test_hints: List[TestHint] = Field(
        default_factory=list,
        description="Likely exam topics mentioned by instructor"
    )
    review_questions: List[ReviewQuestion] = Field(
        default_factory=list,
        description="5-10 study questions based on content"
    )
    study_flashcards: List[Flashcard] = Field(
        default_factory=list,
        description="Optional flashcards for key concepts"
    )

    # Metadata
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    processing_model: Optional[str] = Field(None, description="LLM model used for generation")


class ClassSession(BaseModel):
    """A single lecture/class recording session."""
    session_id: str = Field(..., description="Unique session identifier")
    user_id: str = Field(..., description="Owner user ID (from auth)")
    title: str = Field(..., description="Class title or subject")
    subject: Optional[str] = Field(None, description="Subject/course name")

    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = Field(None, description="When recording started")
    ended_at: Optional[datetime] = Field(None, description="When recording ended")

    # Status
    status: SessionStatus = Field(default=SessionStatus.CREATED)
    duration_seconds: Optional[int] = Field(None, description="Recording duration in seconds")

    # References to stored artifacts
    transcript_ref: Optional[str] = Field(None, description="Reference to stored transcript")
    notes_ref: Optional[str] = Field(None, description="Reference to stored notes")
    audio_ref: Optional[str] = Field(None, description="Reference to audio file (for retention)")

    # Retention management
    retention_delete_at: Optional[datetime] = Field(
        None,
        description="Timestamp when audio should be auto-deleted"
    )
    transcript_delete_at: Optional[datetime] = Field(
        None,
        description="Timestamp when transcript should be auto-deleted"
    )

    # Processing metadata
    error_message: Optional[str] = Field(None, description="Error details if status is FAILED")
    processing_started_at: Optional[datetime] = Field(None)
    processing_completed_at: Optional[datetime] = Field(None)


# Request/Response Models

class CreateSessionRequest(BaseModel):
    """Request to create a new lecture session."""
    title: str = Field(..., min_length=1, max_length=200, description="Class/lecture title")
    subject: Optional[str] = Field(None, max_length=100, description="Subject or course name")


class CreateSessionResponse(BaseModel):
    """Response after creating a session."""
    session_id: str
    status: SessionStatus
    created_at: datetime


class SessionListItem(BaseModel):
    """Summary item for session listings."""
    session_id: str
    title: str
    subject: Optional[str]
    status: SessionStatus
    created_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    duration_seconds: Optional[int]
    has_notes: bool = False


class SessionListResponse(BaseModel):
    """Response for listing sessions."""
    sessions: List[SessionListItem]
    total: int
    limit: int
    offset: int


class SessionDetailResponse(BaseModel):
    """Full session details."""
    session_id: str
    title: str
    subject: Optional[str]
    status: SessionStatus
    created_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    duration_seconds: Optional[int]
    has_transcript: bool = False
    has_notes: bool = False
    error_message: Optional[str] = None
    retention_delete_at: Optional[datetime] = None


class UploadAudioRequest(BaseModel):
    """Request metadata for audio upload."""
    audio_format: str = Field(default="wav", description="Audio format (wav, mp3, etc.)")
    duration_seconds: Optional[int] = Field(None, description="Audio duration if known")


class FinalizeSessionRequest(BaseModel):
    """Request to finalize and process a session."""
    transcript_text: Optional[str] = Field(
        None,
        description="Pre-existing transcript text (if using external STT)"
    )


class NotesResponse(BaseModel):
    """Response containing generated lecture notes."""
    session_id: str
    title: str
    subject: Optional[str]
    notes: LectureNotes
    transcript_preview: Optional[str] = Field(
        None,
        description="First 500 chars of transcript for reference"
    )


class ErrorResponse(BaseModel):
    """Standard error response."""
    error: str
    detail: Optional[str] = None
