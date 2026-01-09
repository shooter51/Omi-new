"""
Output Schema Tests for Lecture Notes Plugin

Tests that verify the notes processing pipeline produces
correctly structured output with all required fields.
"""

import pytest
from datetime import datetime

from models import (
    LectureNotes,
    StructuredHeading,
    KeyTerm,
    HomeworkItem,
    TestHint,
    ReviewQuestion,
    Flashcard,
)


class TestLectureNotesSchema:
    """Test the LectureNotes model schema."""

    def test_lecture_notes_has_all_required_fields(self):
        """LectureNotes should have all required output fields."""
        notes = LectureNotes()

        # Check all fields exist
        assert hasattr(notes, "structured_notes")
        assert hasattr(notes, "concise_summary")
        assert hasattr(notes, "key_terms")
        assert hasattr(notes, "homework_and_deadlines")
        assert hasattr(notes, "test_hints")
        assert hasattr(notes, "review_questions")
        assert hasattr(notes, "study_flashcards")
        assert hasattr(notes, "generated_at")
        assert hasattr(notes, "processing_model")

    def test_lecture_notes_default_values(self):
        """LectureNotes should have sensible defaults."""
        notes = LectureNotes()

        assert notes.structured_notes == []
        assert notes.concise_summary == []
        assert notes.key_terms == []
        assert notes.homework_and_deadlines == []
        assert notes.test_hints == []
        assert notes.review_questions == []
        assert notes.study_flashcards == []
        assert isinstance(notes.generated_at, datetime)

    def test_lecture_notes_serialization(self):
        """LectureNotes should serialize to JSON correctly."""
        notes = LectureNotes(
            structured_notes=[
                StructuredHeading(heading="Topic 1", bullets=["Point A", "Point B"])
            ],
            concise_summary=["Summary point 1"],
            key_terms=[KeyTerm(term="Test", definition="A test term")],
            homework_and_deadlines=[HomeworkItem(item="Read chapter", due_date="Friday")],
            test_hints=[TestHint(topic="Important topic", context="Will be on exam")],
            review_questions=[ReviewQuestion(question="What is X?", answer_hint="Y")],
            study_flashcards=[Flashcard(front="Q", back="A")],
            processing_model="gpt-4o-mini",
        )

        # Serialize to JSON
        json_str = notes.model_dump_json()
        assert json_str is not None
        assert len(json_str) > 0

        # Deserialize back
        restored = LectureNotes.model_validate_json(json_str)
        assert restored.structured_notes[0].heading == "Topic 1"
        assert restored.key_terms[0].term == "Test"
        assert restored.processing_model == "gpt-4o-mini"

    def test_structured_heading_schema(self):
        """StructuredHeading should have heading and bullets."""
        heading = StructuredHeading(
            heading="Main Topic",
            bullets=["Point 1", "Point 2", "Point 3"]
        )

        assert heading.heading == "Main Topic"
        assert len(heading.bullets) == 3
        assert "Point 1" in heading.bullets

    def test_key_term_schema(self):
        """KeyTerm should have term and definition."""
        term = KeyTerm(term="Mitochondria", definition="Powerhouse of the cell")

        assert term.term == "Mitochondria"
        assert term.definition == "Powerhouse of the cell"

    def test_homework_item_schema(self):
        """HomeworkItem should have item and optional due_date."""
        # With due date
        hw1 = HomeworkItem(item="Read Chapter 5", due_date="Next Monday")
        assert hw1.item == "Read Chapter 5"
        assert hw1.due_date == "Next Monday"

        # Without due date
        hw2 = HomeworkItem(item="Review notes")
        assert hw2.item == "Review notes"
        assert hw2.due_date is None

    def test_test_hint_schema(self):
        """TestHint should have topic and optional context."""
        # With context
        hint1 = TestHint(topic="Cell division", context="Professor mentioned this 3 times")
        assert hint1.topic == "Cell division"
        assert hint1.context == "Professor mentioned this 3 times"

        # Without context
        hint2 = TestHint(topic="Photosynthesis")
        assert hint2.topic == "Photosynthesis"
        assert hint2.context is None

    def test_review_question_schema(self):
        """ReviewQuestion should have question and optional answer_hint."""
        # With hint
        q1 = ReviewQuestion(
            question="What is the function of ribosomes?",
            answer_hint="Think about protein synthesis"
        )
        assert "ribosomes" in q1.question
        assert "protein" in q1.answer_hint

        # Without hint
        q2 = ReviewQuestion(question="Explain mitosis.")
        assert q2.question == "Explain mitosis."
        assert q2.answer_hint is None

    def test_flashcard_schema(self):
        """Flashcard should have front and back."""
        card = Flashcard(
            front="What organelle produces ATP?",
            back="Mitochondria"
        )

        assert "ATP" in card.front
        assert card.back == "Mitochondria"


class TestProcessingPipeline:
    """Test the notes processing functions."""

    def test_parse_notes_response_handles_complete_data(self):
        """Parser should handle complete, well-formed data."""
        from processing import _parse_notes_response

        data = {
            "structured_notes": [
                {"heading": "Topic 1", "bullets": ["Point A", "Point B"]}
            ],
            "concise_summary": ["Summary 1", "Summary 2"],
            "key_terms": [
                {"term": "Term1", "definition": "Def1"}
            ],
            "homework_and_deadlines": [
                {"item": "Homework 1", "due_date": "Friday"}
            ],
            "test_hints": [
                {"topic": "Topic X", "context": "Important"}
            ],
            "review_questions": [
                {"question": "Q1?", "answer_hint": "Hint1"}
            ],
            "study_flashcards": [
                {"front": "F1", "back": "B1"}
            ]
        }

        notes = _parse_notes_response(data, "test-model")

        assert len(notes.structured_notes) == 1
        assert notes.structured_notes[0].heading == "Topic 1"
        assert len(notes.concise_summary) == 2
        assert len(notes.key_terms) == 1
        assert notes.key_terms[0].term == "Term1"
        assert len(notes.homework_and_deadlines) == 1
        assert len(notes.test_hints) == 1
        assert len(notes.review_questions) == 1
        assert len(notes.study_flashcards) == 1
        assert notes.processing_model == "test-model"

    def test_parse_notes_response_handles_empty_data(self):
        """Parser should handle empty/minimal data gracefully."""
        from processing import _parse_notes_response

        data = {}

        notes = _parse_notes_response(data, "test-model")

        assert notes.structured_notes == []
        assert notes.concise_summary == []
        assert notes.key_terms == []
        assert notes.homework_and_deadlines == []
        assert notes.test_hints == []
        assert notes.review_questions == []
        assert notes.study_flashcards == []

    def test_parse_notes_response_handles_malformed_items(self):
        """Parser should skip malformed items without crashing."""
        from processing import _parse_notes_response

        data = {
            "structured_notes": [
                {"heading": "Valid", "bullets": ["point"]},
                {"invalid": "no heading"},  # Missing heading
                "just a string",  # Not a dict
            ],
            "key_terms": [
                {"term": "Valid", "definition": "Def"},
                {"only_term": "No definition field"},  # Missing required field
            ],
            "concise_summary": [
                "Valid point",
                123,  # Not a string (will be converted)
            ],
        }

        notes = _parse_notes_response(data, "test-model")

        # Should have the valid items
        assert len(notes.structured_notes) == 1
        assert notes.structured_notes[0].heading == "Valid"
        assert len(notes.key_terms) == 1
        assert len(notes.concise_summary) == 2  # Both converted to strings

    def test_parse_notes_response_limits_summary_to_12(self):
        """Parser should limit summary to max 12 items."""
        from processing import _parse_notes_response

        data = {
            "concise_summary": [f"Point {i}" for i in range(20)]
        }

        notes = _parse_notes_response(data, "test-model")

        assert len(notes.concise_summary) == 12

    def test_parse_notes_response_limits_questions_to_10(self):
        """Parser should limit review questions to max 10."""
        from processing import _parse_notes_response

        data = {
            "review_questions": [
                {"question": f"Question {i}?"} for i in range(15)
            ]
        }

        notes = _parse_notes_response(data, "test-model")

        assert len(notes.review_questions) == 10


class TestMarkdownGeneration:
    """Test Markdown output generation."""

    def test_generate_markdown_basic(self):
        """Should generate valid Markdown from notes."""
        from processing import generate_markdown_notes

        notes = LectureNotes(
            structured_notes=[
                StructuredHeading(heading="Introduction", bullets=["Point 1", "Point 2"])
            ],
            concise_summary=["Main takeaway"],
            key_terms=[KeyTerm(term="Example", definition="A sample term")],
        )

        md = generate_markdown_notes(notes, title="Test Lecture", subject="TEST101")

        assert "# Test Lecture" in md
        assert "TEST101" in md
        assert "## Summary" in md
        assert "Main takeaway" in md
        assert "## Lecture Notes" in md
        assert "### Introduction" in md
        assert "Point 1" in md
        assert "## Key Terms" in md
        assert "**Example**" in md

    def test_generate_markdown_with_all_sections(self):
        """Should include all sections when data is present."""
        from processing import generate_markdown_notes

        notes = LectureNotes(
            structured_notes=[StructuredHeading(heading="Topic", bullets=["Point"])],
            concise_summary=["Summary"],
            key_terms=[KeyTerm(term="Term", definition="Def")],
            homework_and_deadlines=[HomeworkItem(item="HW", due_date="Friday")],
            test_hints=[TestHint(topic="Exam topic", context="Important")],
            review_questions=[ReviewQuestion(question="Q?", answer_hint="A")],
            study_flashcards=[Flashcard(front="F", back="B")],
        )

        md = generate_markdown_notes(notes)

        assert "## Summary" in md
        assert "## Lecture Notes" in md
        assert "## Key Terms" in md
        assert "## Assignments & Deadlines" in md
        assert "## Exam Topics" in md
        assert "## Review Questions" in md
        assert "## Study Flashcards" in md

    def test_generate_markdown_skips_empty_sections(self):
        """Should not include sections with no data."""
        from processing import generate_markdown_notes

        notes = LectureNotes(
            concise_summary=["Only summary"],
            # All other fields empty
        )

        md = generate_markdown_notes(notes)

        assert "## Summary" in md
        assert "## Lecture Notes" not in md
        assert "## Key Terms" not in md
        assert "## Assignments" not in md


class TestAPIResponseSchemas:
    """Test API response model schemas."""

    def test_session_list_response_schema(self, client, user_a_id, sample_session_user_a):
        """Session list should have correct schema."""
        response = client.get("/sessions", params={"uid": user_a_id})
        assert response.status_code == 200

        data = response.json()

        # Check top-level fields
        assert "sessions" in data
        assert "total" in data
        assert "limit" in data
        assert "offset" in data

        # Check session item fields
        if data["sessions"]:
            session = data["sessions"][0]
            assert "session_id" in session
            assert "title" in session
            assert "status" in session
            assert "created_at" in session
            assert "has_notes" in session

    def test_session_detail_response_schema(self, client, user_a_id, sample_session_user_a):
        """Session detail should have correct schema."""
        response = client.get(
            f"/sessions/{sample_session_user_a.session_id}",
            params={"uid": user_a_id}
        )
        assert response.status_code == 200

        data = response.json()

        # Check required fields
        assert "session_id" in data
        assert "title" in data
        assert "status" in data
        assert "created_at" in data
        assert "has_transcript" in data
        assert "has_notes" in data

    def test_notes_response_schema(self, client, user_a_id, sample_session_user_a):
        """Notes response should have correct schema."""
        response = client.get(
            f"/sessions/{sample_session_user_a.session_id}/notes",
            params={"uid": user_a_id}
        )
        assert response.status_code == 200

        data = response.json()

        # Check top-level fields
        assert "session_id" in data
        assert "title" in data
        assert "notes" in data

        # Check notes structure
        notes = data["notes"]
        assert "structured_notes" in notes
        assert "concise_summary" in notes
        assert "key_terms" in notes
        assert "homework_and_deadlines" in notes
        assert "test_hints" in notes
        assert "review_questions" in notes
        assert "study_flashcards" in notes

    def test_create_session_response_schema(self, client, user_a_id):
        """Create session response should have correct schema."""
        response = client.post(
            "/sessions",
            params={"uid": user_a_id},
            json={"title": "Test Session", "subject": "TEST"}
        )
        assert response.status_code == 200

        data = response.json()

        assert "session_id" in data
        assert "status" in data
        assert "created_at" in data
        assert data["status"] == "created"
