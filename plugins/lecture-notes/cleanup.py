"""
Lecture Notes Plugin - Retention Cleanup Job

Handles automatic deletion of audio and transcript data based on
configurable retention policies.
"""

import logging
import os
from datetime import datetime
from typing import Optional

from db import get_database, SessionDatabase

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def run_cleanup(
    db: Optional[SessionDatabase] = None,
    dry_run: bool = False,
) -> dict:
    """
    Run the retention cleanup job.

    Deletes:
    1. Audio files past their retention period (retention_delete_at)
    2. Transcripts past their retention period (transcript_delete_at)

    Args:
        db: Database instance (optional, will create one if not provided)
        dry_run: If True, don't actually delete, just report what would be deleted

    Returns:
        Dictionary with cleanup statistics
    """
    if db is None:
        db = get_database()

    now = datetime.utcnow()
    stats = {
        "audio_deleted": 0,
        "audio_errors": 0,
        "transcripts_deleted": 0,
        "transcript_errors": 0,
        "dry_run": dry_run,
        "run_at": now.isoformat(),
    }

    logger.info(f"Starting retention cleanup job (dry_run={dry_run})")

    # Get sessions needing cleanup
    try:
        cleanup_items = db.get_sessions_for_cleanup(
            audio_before=now,
            transcript_before=now,
        )
    except Exception as e:
        logger.error(f"Failed to query sessions for cleanup: {e}")
        return {"error": str(e), **stats}

    logger.info(f"Found {len(cleanup_items)} items to clean up")

    for user_id, session_id, cleanup_type in cleanup_items:
        try:
            if cleanup_type == "audio":
                if dry_run:
                    logger.info(f"[DRY RUN] Would delete audio for session {session_id}")
                else:
                    success = db.delete_audio(user_id, session_id)
                    if success:
                        logger.info(f"Deleted audio for session {session_id}")
                        stats["audio_deleted"] += 1
                    else:
                        stats["audio_errors"] += 1

            elif cleanup_type == "transcript":
                if dry_run:
                    logger.info(f"[DRY RUN] Would delete transcript for session {session_id}")
                else:
                    success = db.delete_transcript(user_id, session_id)
                    if success:
                        logger.info(f"Deleted transcript for session {session_id}")
                        stats["transcripts_deleted"] += 1
                    else:
                        stats["transcript_errors"] += 1

        except Exception as e:
            logger.error(f"Error cleaning up {cleanup_type} for session {session_id}: {e}")
            if cleanup_type == "audio":
                stats["audio_errors"] += 1
            else:
                stats["transcript_errors"] += 1

    logger.info(f"Cleanup complete: {stats}")
    return stats


def schedule_cleanup():
    """
    Schedule the cleanup job to run periodically.

    This can be called from a cron job, Celery beat, or cloud scheduler.
    """
    # For simple deployments, just run immediately
    return run_cleanup()


# CLI interface for manual runs
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run lecture notes retention cleanup")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Don't actually delete, just show what would be deleted"
    )
    parser.add_argument(
        "--db-path",
        default=os.getenv("LECTURE_NOTES_DB_PATH", "lecture_notes.db"),
        help="Path to SQLite database (for local development)"
    )

    args = parser.parse_args()

    # Set environment for SQLite if using local DB
    if not os.getenv("FIRESTORE_PROJECT"):
        os.environ["LECTURE_NOTES_DB_PATH"] = args.db_path

    result = run_cleanup(dry_run=args.dry_run)

    print("\nCleanup Results:")
    print(f"  Audio deleted: {result.get('audio_deleted', 0)}")
    print(f"  Audio errors: {result.get('audio_errors', 0)}")
    print(f"  Transcripts deleted: {result.get('transcripts_deleted', 0)}")
    print(f"  Transcript errors: {result.get('transcript_errors', 0)}")
