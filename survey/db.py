"""Data storage for participants and their answers.

The app stores only a random participant ID and the answers. It stores no
names, email addresses or other personal details.

This uses SQLite so that the app runs in a Codespace with no setup. In the
cloud the same tables live in a managed database in a UK region.
"""

import sqlite3
import uuid
from pathlib import Path

from flask import Flask, current_app, g

from survey.questions import QUESTION_COUNT

SCHEMA = """
CREATE TABLE IF NOT EXISTS participant (
    id TEXT PRIMARY KEY,
    completed INTEGER NOT NULL DEFAULT 0,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS answer (
    participant_id TEXT NOT NULL REFERENCES participant (id),
    question_number INTEGER NOT NULL CHECK (question_number BETWEEN 1 AND 4),
    score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 10),
    PRIMARY KEY (participant_id, question_number)
);
"""


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    db = get_db()
    db.executescript(SCHEMA)
    db.commit()


def init_app(app: Flask) -> None:
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()


def create_participant() -> str:
    participant_id = uuid.uuid4().hex
    db = get_db()
    db.execute("INSERT INTO participant (id) VALUES (?)", (participant_id,))
    db.commit()
    return participant_id


def get_participant(participant_id: str) -> sqlite3.Row | None:
    return get_db().execute(
        "SELECT id, completed FROM participant WHERE id = ?", (participant_id,)
    ).fetchone()


def get_answers(participant_id: str) -> dict[int, int]:
    rows = get_db().execute(
        "SELECT question_number, score FROM answer WHERE participant_id = ?",
        (participant_id,),
    )
    return {row["question_number"]: row["score"] for row in rows}


def save_answer(participant_id: str, question_number: int, score: int) -> bool:
    """Save or replace an answer. Returns False if the participant has already submitted."""
    db = get_db()
    cursor = db.execute(
        """
        INSERT INTO answer (participant_id, question_number, score)
        SELECT id, ?, ? FROM participant WHERE id = ? AND completed = 0
        ON CONFLICT (participant_id, question_number) DO UPDATE SET score = excluded.score
        """,
        (question_number, score, participant_id),
    )
    db.commit()
    return cursor.rowcount == 1


def submit(participant_id: str) -> bool:
    """Mark the survey as complete. Returns False unless every question is answered
    and the participant hasn't already submitted."""
    db = get_db()
    cursor = db.execute(
        """
        UPDATE participant
        SET completed = 1, completed_at = datetime('now')
        WHERE id = ? AND completed = 0
          AND (SELECT COUNT(*) FROM answer WHERE participant_id = participant.id) = ?
        """,
        (participant_id, QUESTION_COUNT),
    )
    db.commit()
    return cursor.rowcount == 1
