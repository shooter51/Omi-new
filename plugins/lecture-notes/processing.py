"""
Lecture Notes Plugin - Notes Processing Pipeline

Transforms raw lecture transcripts into structured, high-quality study notes
using LLM-based analysis. Filters out non-instructional content.
"""

import json
import logging
import os
from typing import Optional

from openai import OpenAI

from models import (
    LectureNotes,
    StructuredHeading,
    KeyTerm,
    HomeworkItem,
    TestHint,
    ReviewQuestion,
    Flashcard,
)

logger = logging.getLogger(__name__)

# System prompt for lecture notes generation
LECTURE_NOTES_SYSTEM_PROMPT = """You are an expert academic assistant specializing in creating high-quality study notes from lecture transcripts.

Your task is to analyze a lecture transcript and produce comprehensive, well-organized study materials.

IMPORTANT GUIDELINES:
1. FOCUS ONLY on instructional/educational content - what the instructor is teaching
2. EXCLUDE personal conversations, gossip, off-topic discussions, administrative chatter unrelated to course content
3. Be ACCURATE - only include information that was actually covered in the lecture
4. Be CLEAR and CONCISE - use precise language appropriate for studying
5. Organize information LOGICALLY - group related concepts together
6. Identify what the instructor emphasized as important for exams or assignments

OUTPUT FORMAT (JSON):
{
  "structured_notes": [
    {
      "heading": "Main Topic 1",
      "bullets": ["Key point 1", "Key point 2", ...]
    }
  ],
  "concise_summary": ["Summary point 1", "Summary point 2", ...],  // MAX 12 bullets
  "key_terms": [
    {"term": "Technical term", "definition": "Clear definition"}
  ],
  "homework_and_deadlines": [
    {"item": "Assignment description", "due_date": "Date if mentioned or null"}
  ],
  "test_hints": [
    {"topic": "Topic likely on exam", "context": "What instructor said about it"}
  ],
  "review_questions": [
    {"question": "Question to test understanding", "answer_hint": "Brief hint or null"}
  ],
  "study_flashcards": [
    {"front": "Question or term", "back": "Answer or definition"}
  ]
}

QUALITY REQUIREMENTS:
- structured_notes: Comprehensive but organized hierarchically
- concise_summary: High-level takeaways, max 12 bullets
- key_terms: Include definitions that would appear on vocabulary quizzes
- homework_and_deadlines: Extract ANY mentioned assignments, readings, or due dates
- test_hints: Phrases like "this will be on the test", "important for the exam", "make sure you understand this"
- review_questions: 5-10 questions that test comprehension of key concepts
- study_flashcards: Optional but helpful, 5-15 cards for key terms/concepts

If a section has no relevant content, return an empty array for that field."""

# Fallback prompt for shorter/simpler processing
SIMPLE_NOTES_PROMPT = """Analyze this lecture transcript and extract:
1. Main topics covered (as bullet points)
2. Key terms and definitions
3. Any homework or assignments mentioned
4. Important points the instructor emphasized

Focus only on educational content. Ignore off-topic conversations.

Transcript:
{transcript}"""


def get_openai_client() -> OpenAI:
    """Get configured OpenAI client."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY environment variable is required")

    base_url = os.getenv("OPENAI_API_BASE")  # Optional for compatible APIs
    if base_url:
        return OpenAI(api_key=api_key, base_url=base_url)
    return OpenAI(api_key=api_key)


def process_transcript_to_notes(
    transcript: str,
    title: str = "",
    subject: str = "",
    model: str = None,
) -> LectureNotes:
    """
    Process a lecture transcript into structured notes using LLM.

    Args:
        transcript: The raw transcript text
        title: Optional lecture title for context
        subject: Optional subject/course name for context
        model: LLM model to use (defaults to env var or gpt-4o-mini)

    Returns:
        LectureNotes object with all structured fields populated
    """
    if not transcript or not transcript.strip():
        raise ValueError("Transcript is empty or contains only whitespace")

    # Get model from env or use default
    model = model or os.getenv("LECTURE_NOTES_MODEL", "gpt-4o-mini")

    client = get_openai_client()

    # Build context prefix
    context = ""
    if title:
        context += f"Lecture Title: {title}\n"
    if subject:
        context += f"Subject/Course: {subject}\n"
    if context:
        context += "\n"

    # Truncate very long transcripts to fit context window
    max_transcript_chars = int(os.getenv("LECTURE_NOTES_MAX_TRANSCRIPT_CHARS", "100000"))
    if len(transcript) > max_transcript_chars:
        logger.warning(f"Transcript truncated from {len(transcript)} to {max_transcript_chars} chars")
        transcript = transcript[:max_transcript_chars] + "\n\n[Transcript truncated due to length...]"

    user_message = f"{context}TRANSCRIPT:\n\n{transcript}"

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": LECTURE_NOTES_SYSTEM_PROMPT},
                {"role": "user", "content": user_message}
            ],
            response_format={"type": "json_object"},
            temperature=0.3,  # Lower temperature for more consistent output
            max_tokens=4096,
        )

        # Parse the JSON response
        raw_output = response.choices[0].message.content
        notes_data = json.loads(raw_output)

        # Convert to LectureNotes model with validation
        notes = _parse_notes_response(notes_data, model)

        return notes

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse LLM response as JSON: {e}")
        raise ValueError(f"LLM returned invalid JSON: {e}")
    except Exception as e:
        logger.error(f"Error processing transcript: {e}")
        raise


def _parse_notes_response(data: dict, model: str) -> LectureNotes:
    """
    Parse and validate the LLM response into a LectureNotes object.

    Handles missing or malformed fields gracefully.
    """
    # Parse structured notes
    structured_notes = []
    for item in data.get("structured_notes", []):
        if isinstance(item, dict) and "heading" in item:
            structured_notes.append(StructuredHeading(
                heading=item.get("heading", ""),
                bullets=item.get("bullets", []) if isinstance(item.get("bullets"), list) else []
            ))

    # Parse concise summary (ensure max 12 items)
    summary = data.get("concise_summary", [])
    if isinstance(summary, list):
        concise_summary = [str(s) for s in summary[:12]]
    else:
        concise_summary = []

    # Parse key terms
    key_terms = []
    for item in data.get("key_terms", []):
        if isinstance(item, dict) and "term" in item:
            key_terms.append(KeyTerm(
                term=item.get("term", ""),
                definition=item.get("definition", "")
            ))

    # Parse homework items
    homework = []
    for item in data.get("homework_and_deadlines", []):
        if isinstance(item, dict) and "item" in item:
            homework.append(HomeworkItem(
                item=item.get("item", ""),
                due_date=item.get("due_date")
            ))

    # Parse test hints
    test_hints = []
    for item in data.get("test_hints", []):
        if isinstance(item, dict) and "topic" in item:
            test_hints.append(TestHint(
                topic=item.get("topic", ""),
                context=item.get("context")
            ))

    # Parse review questions (ensure 5-10)
    review_questions = []
    for item in data.get("review_questions", [])[:10]:
        if isinstance(item, dict) and "question" in item:
            review_questions.append(ReviewQuestion(
                question=item.get("question", ""),
                answer_hint=item.get("answer_hint")
            ))

    # Parse flashcards (optional)
    flashcards = []
    for item in data.get("study_flashcards", []):
        if isinstance(item, dict) and "front" in item and "back" in item:
            flashcards.append(Flashcard(
                front=item.get("front", ""),
                back=item.get("back", "")
            ))

    return LectureNotes(
        structured_notes=structured_notes,
        concise_summary=concise_summary,
        key_terms=key_terms,
        homework_and_deadlines=homework,
        test_hints=test_hints,
        review_questions=review_questions,
        study_flashcards=flashcards,
        processing_model=model,
    )


def generate_markdown_notes(notes: LectureNotes, title: str = "", subject: str = "") -> str:
    """
    Convert LectureNotes to a readable Markdown format.

    Args:
        notes: The structured notes object
        title: Optional lecture title
        subject: Optional subject name

    Returns:
        Formatted Markdown string
    """
    lines = []

    # Header
    if title:
        lines.append(f"# {title}")
        if subject:
            lines.append(f"*{subject}*")
        lines.append("")
    elif subject:
        lines.append(f"# {subject} - Lecture Notes")
        lines.append("")

    # Summary
    if notes.concise_summary:
        lines.append("## Summary")
        for point in notes.concise_summary:
            lines.append(f"- {point}")
        lines.append("")

    # Main Notes
    if notes.structured_notes:
        lines.append("## Lecture Notes")
        for section in notes.structured_notes:
            lines.append(f"### {section.heading}")
            for bullet in section.bullets:
                lines.append(f"- {bullet}")
            lines.append("")

    # Key Terms
    if notes.key_terms:
        lines.append("## Key Terms")
        for term in notes.key_terms:
            lines.append(f"**{term.term}**: {term.definition}")
            lines.append("")

    # Homework & Deadlines
    if notes.homework_and_deadlines:
        lines.append("## Assignments & Deadlines")
        for hw in notes.homework_and_deadlines:
            due = f" (Due: {hw.due_date})" if hw.due_date else ""
            lines.append(f"- [ ] {hw.item}{due}")
        lines.append("")

    # Test Hints
    if notes.test_hints:
        lines.append("## Exam Topics")
        for hint in notes.test_hints:
            context = f" - *{hint.context}*" if hint.context else ""
            lines.append(f"- **{hint.topic}**{context}")
        lines.append("")

    # Review Questions
    if notes.review_questions:
        lines.append("## Review Questions")
        for i, q in enumerate(notes.review_questions, 1):
            lines.append(f"{i}. {q.question}")
            if q.answer_hint:
                lines.append(f"   > Hint: {q.answer_hint}")
        lines.append("")

    # Flashcards
    if notes.study_flashcards:
        lines.append("## Study Flashcards")
        for card in notes.study_flashcards:
            lines.append(f"<details>")
            lines.append(f"<summary>{card.front}</summary>")
            lines.append(f"{card.back}")
            lines.append(f"</details>")
            lines.append("")

    # Footer
    lines.append("---")
    lines.append(f"*Generated by Lecture Notes Plugin*")

    return "\n".join(lines)


async def process_transcript_async(
    transcript: str,
    title: str = "",
    subject: str = "",
    model: str = None,
) -> LectureNotes:
    """
    Async wrapper for transcript processing.

    For use in async FastAPI endpoints. Runs the synchronous
    OpenAI call in a thread pool.
    """
    import asyncio
    from functools import partial

    loop = asyncio.get_event_loop()
    func = partial(process_transcript_to_notes, transcript, title, subject, model)
    return await loop.run_in_executor(None, func)
