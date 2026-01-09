"""
Pytest configuration and fixtures for Lecture Notes Plugin tests.
"""

import os
import sys
import tempfile
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import app
from db import SQLiteSessionDatabase
from models import ClassSession, SessionStatus, LectureNotes


@pytest.fixture
def temp_db():
    """Create a temporary SQLite database for testing."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    db = SQLiteSessionDatabase(db_path)
    yield db

    # Cleanup
    try:
        os.unlink(db_path)
    except OSError:
        pass


@pytest.fixture
def client(temp_db, monkeypatch):
    """Create a test client with isolated database."""
    # Patch the get_database function to return our test database
    def mock_get_db():
        return temp_db

    monkeypatch.setattr("main.get_database", mock_get_db)

    with TestClient(app) as c:
        yield c


@pytest.fixture
def user_a_id():
    """User A identifier for tests."""
    return "user_a_test_12345678"


@pytest.fixture
def user_b_id():
    """User B identifier for tests."""
    return "user_b_test_87654321"


@pytest.fixture
def sample_session_user_a(temp_db, user_a_id):
    """Create a sample session for User A."""
    session = ClassSession(
        session_id="session_a_001",
        user_id=user_a_id,
        title="Biology 101 - Cell Structure",
        subject="BIO101",
        status=SessionStatus.READY,
        created_at=datetime.utcnow(),
        started_at=datetime.utcnow(),
        ended_at=datetime.utcnow() + timedelta(hours=1),
        duration_seconds=3600,
        retention_delete_at=datetime.utcnow() + timedelta(days=7),
    )
    temp_db.create_session(session)

    # Add transcript and notes
    temp_db.store_transcript(user_a_id, session.session_id, "Sample transcript for Biology lecture...")

    notes = LectureNotes(
        structured_notes=[{"heading": "Cell Structure", "bullets": ["Cells are basic unit of life"]}],
        concise_summary=["Cells are fundamental units"],
        key_terms=[{"term": "Mitochondria", "definition": "Powerhouse of the cell"}],
        homework_and_deadlines=[{"item": "Read Chapter 3", "due_date": "Friday"}],
        test_hints=[{"topic": "Cell organelles", "context": "Important for exam"}],
        review_questions=[{"question": "What is the function of mitochondria?", "answer_hint": "Energy"}],
        study_flashcards=[{"front": "Mitochondria function?", "back": "Energy production"}],
    )
    temp_db.store_notes(user_a_id, session.session_id, notes)

    return session


@pytest.fixture
def sample_session_user_b(temp_db, user_b_id):
    """Create a sample session for User B."""
    session = ClassSession(
        session_id="session_b_001",
        user_id=user_b_id,
        title="Chemistry 201 - Organic Compounds",
        subject="CHEM201",
        status=SessionStatus.READY,
        created_at=datetime.utcnow(),
        started_at=datetime.utcnow(),
        ended_at=datetime.utcnow() + timedelta(hours=1),
        duration_seconds=3600,
        retention_delete_at=datetime.utcnow() + timedelta(days=7),
    )
    temp_db.create_session(session)

    # Add transcript and notes
    temp_db.store_transcript(user_b_id, session.session_id, "Sample transcript for Chemistry lecture...")

    notes = LectureNotes(
        structured_notes=[{"heading": "Organic Chemistry", "bullets": ["Carbon compounds"]}],
        concise_summary=["Organic chemistry studies carbon"],
        key_terms=[{"term": "Hydrocarbon", "definition": "Compound of H and C"}],
        homework_and_deadlines=[],
        test_hints=[],
        review_questions=[{"question": "What is organic chemistry?", "answer_hint": "Carbon"}],
        study_flashcards=[],
    )
    temp_db.store_notes(user_b_id, session.session_id, notes)

    return session


@pytest.fixture
def sample_transcript():
    """Sample lecture transcript for testing."""
    return """
    Good morning everyone. Today we're going to cover cell biology.

    The cell is the basic structural and functional unit of all living organisms.
    There are two main types of cells: prokaryotic and eukaryotic.

    Key organelles you need to know for the exam:
    - The nucleus contains the genetic material
    - Mitochondria are the powerhouse of the cell
    - The endoplasmic reticulum is involved in protein synthesis

    For homework, please read Chapter 3 by Friday.
    Also, there's a quiz next Wednesday on cell organelles.

    This will definitely be on the midterm, so make sure you understand
    the differences between prokaryotic and eukaryotic cells.

    Any questions? Great, see you next time.
    """
