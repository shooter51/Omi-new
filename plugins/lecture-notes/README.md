# Lecture Notes Plugin for Omi

Transform your lecture recordings into structured, high-quality study notes automatically.

## Overview

The Lecture Notes plugin is designed for students who record individual classes and want to generate comprehensive study materials. It processes lecture transcripts to create:

- **Structured Notes**: Organized headings with bullet points
- **Concise Summary**: High-level takeaways (max 12 points)
- **Key Terms & Definitions**: Vocabulary for review
- **Homework & Deadlines**: Extracted assignments with due dates
- **Test Hints**: Topics the instructor emphasized for exams
- **Review Questions**: Self-test questions (5-10 per lecture)
- **Study Flashcards**: Quick review cards for key concepts

## Design Principles

### Session-Based Recording

This plugin uses a **bounded session model** - you explicitly start and stop recording for each class. There is no "always-on" recording:

1. Create a session before class starts
2. Record during the lecture
3. Finalize the session when class ends
4. Get your structured notes

### Privacy First

- **Per-user data isolation**: Your sessions are only accessible by you
- **No cross-user access**: Users cannot see each other's data
- **Configurable retention**: Audio and transcripts auto-delete after your configured period
- **Notes persist**: Your generated notes remain available long-term

## Installation

### Enable in Omi

1. Open the Omi app
2. Go to Apps/Plugins
3. Search for "Lecture Notes"
4. Enable the plugin

### Self-Hosted Deployment

For self-hosted deployments:

```bash
# Clone the plugin
cd plugins/lecture-notes

# Install dependencies
pip install -r requirements.txt

# Copy and configure environment
cp .env.template .env
# Edit .env with your settings

# Run the server
uvicorn main:app --host 0.0.0.0 --port 8000
```

### Docker Deployment

```bash
docker build -t lecture-notes-plugin .
docker run -d \
  -p 8000:8000 \
  -v lecture_data:/data \
  -e OPENAI_API_KEY=your-key \
  lecture-notes-plugin
```

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENAI_API_KEY` | (required) | Your OpenAI API key |
| `LECTURE_NOTES_MODEL` | `gpt-4o-mini` | LLM model for notes generation |
| `LECTURE_NOTES_AUDIO_RETENTION_DAYS` | `7` | Days to keep audio before auto-delete |
| `LECTURE_NOTES_TRANSCRIPT_RETENTION_DAYS` | `30` | Days to keep transcripts (0 = delete after notes) |
| `LECTURE_NOTES_DB_PATH` | `lecture_notes.db` | SQLite database path (dev mode) |
| `FIRESTORE_PROJECT` | (none) | GCP project ID for Firestore (production) |

### Retention Policy

The plugin automatically cleans up data based on your settings:

- **Audio files**: Deleted after `LECTURE_NOTES_AUDIO_RETENTION_DAYS` (default: 7 days)
- **Transcripts**: Deleted after `LECTURE_NOTES_TRANSCRIPT_RETENTION_DAYS` (default: 30 days)
- **Notes**: Retained indefinitely (user can manually delete)

Set `LECTURE_NOTES_TRANSCRIPT_RETENTION_DAYS=0` to delete transcripts immediately after notes are generated.

Run cleanup manually:
```bash
python cleanup.py --dry-run  # Preview what would be deleted
python cleanup.py            # Actually delete expired data
```

## API Reference

### Sessions

#### Create Session
```http
POST /sessions?uid={user_id}
Content-Type: application/json

{
  "title": "Introduction to Psychology",
  "subject": "PSY101"
}
```

Response:
```json
{
  "session_id": "abc123",
  "status": "created",
  "created_at": "2024-01-15T10:00:00Z"
}
```

#### List Sessions
```http
GET /sessions?uid={user_id}&limit=50&offset=0&status=ready
```

#### Get Session Details
```http
GET /sessions/{session_id}?uid={user_id}
```

#### Delete Session
```http
DELETE /sessions/{session_id}?uid={user_id}
```

### Audio Upload

```http
POST /sessions/{session_id}/audio?uid={user_id}
Content-Type: multipart/form-data

audio: [binary audio file]
```

### Finalize & Process

```http
POST /sessions/{session_id}/finalize?uid={user_id}
Content-Type: application/json

{
  "transcript_text": "Optional: provide transcript directly if not using Omi's STT"
}
```

### Get Notes

#### JSON Format
```http
GET /sessions/{session_id}/notes?uid={user_id}
```

Response:
```json
{
  "session_id": "abc123",
  "title": "Introduction to Psychology",
  "notes": {
    "structured_notes": [
      {
        "heading": "What is Psychology?",
        "bullets": [
          "Scientific study of behavior and mental processes",
          "Combines biological and social sciences"
        ]
      }
    ],
    "concise_summary": [
      "Psychology studies behavior and mental processes",
      "Key approaches: biological, cognitive, behavioral"
    ],
    "key_terms": [
      {"term": "Cognition", "definition": "Mental processes including thinking, memory, and perception"}
    ],
    "homework_and_deadlines": [
      {"item": "Read Chapter 1", "due_date": "Friday"}
    ],
    "test_hints": [
      {"topic": "Research methods", "context": "Will be on midterm"}
    ],
    "review_questions": [
      {"question": "What are the main branches of psychology?", "answer_hint": "Think about different perspectives"}
    ],
    "study_flashcards": [
      {"front": "What is cognition?", "back": "Mental processes including thinking, memory, and perception"}
    ]
  }
}
```

#### Markdown Format
```http
GET /sessions/{session_id}/notes/markdown?uid={user_id}
```

## Example Usage

### Python Client

```python
import requests

BASE_URL = "http://localhost:8000"
USER_ID = "your-user-id"

# 1. Create a session
session = requests.post(
    f"{BASE_URL}/sessions",
    params={"uid": USER_ID},
    json={"title": "Calculus Lecture 5", "subject": "MATH201"}
).json()

session_id = session["session_id"]

# 2. Upload audio (or skip if using Omi's transcription)
with open("lecture.wav", "rb") as f:
    requests.post(
        f"{BASE_URL}/sessions/{session_id}/audio",
        params={"uid": USER_ID},
        files={"audio": f}
    )

# 3. Provide transcript and finalize
requests.post(
    f"{BASE_URL}/sessions/{session_id}/finalize",
    params={"uid": USER_ID},
    json={"transcript_text": "Today we'll cover derivatives..."}
)

# 4. Get notes (may need to poll if processing)
notes = requests.get(
    f"{BASE_URL}/sessions/{session_id}/notes",
    params={"uid": USER_ID}
).json()

print(notes["notes"]["concise_summary"])
```

## Privacy & School Policy

### Important Disclaimer

**Before recording any lecture, please:**

1. **Check your institution's policy** on recording lectures
2. **Get instructor permission** if required
3. **Inform other students** if your recording might capture them
4. **Respect intellectual property** - lecture content may be copyrighted

This plugin is designed for **personal study use only**. Do not share recordings or transcripts without permission.

### Data Handling

- All data is stored per-user with strict isolation
- No data is shared between users
- Audio and transcripts are automatically deleted per retention settings
- You can delete any session and all its data at any time

### Recommended Use

- Record only your own classes
- Use for personal study and review
- Delete recordings after the course ends
- Don't share transcripts publicly

## Troubleshooting

### "Notes are still being generated"

Processing can take 30-60 seconds depending on lecture length. Poll the session status or check back shortly.

### "No transcript available"

Either:
1. Upload audio first, or
2. Provide `transcript_text` in the finalize request, or
3. Wait for Omi's transcription to complete

### "Session not found"

The session ID doesn't exist or belongs to a different user. Check your session ID and user authentication.

## Development

### Running Tests

```bash
# Install test dependencies
pip install -r requirements.txt

# Run all tests
pytest tests/ -v

# Run specific test categories
pytest tests/test_auth.py -v        # Authorization tests
pytest tests/test_schema.py -v      # Output schema tests
pytest tests/test_retention.py -v   # Retention tests
```

### Local Development

```bash
# Use SQLite for local development
export LECTURE_NOTES_DB_PATH=./dev.db
export OPENAI_API_KEY=your-key

# Run with auto-reload
uvicorn main:app --reload --port 8000
```

## Contributing

Contributions are welcome! Please:

1. Follow existing code style
2. Add tests for new features
3. Update documentation
4. Submit a pull request

## License

MIT License - See LICENSE file for details.
