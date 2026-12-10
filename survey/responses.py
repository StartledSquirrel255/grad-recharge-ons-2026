"""Saving and reading participants and their answers.

The rest of the app calls these functions, so it doesn't need to know where
the data is kept. There are two stores, with the same methods:

- SQLStore: the Participant model in models.py, in a SQL database. This is the
  default, for your computer, Codespaces and the tests.
- DynamoDBStore (dynamodb_store.py): a DynamoDB table, for running on AWS.
  The app uses it when DYNAMODB_TABLE is set.

create_app picks the store and keeps it in app.extensions["participant_store"].
"""

from flask import current_app
from sqlalchemy import update

from survey import models
from survey.models import Participant, db
from survey.questions import QUESTION_COUNT

# Question number -> column, for example 1 -> Participant.q1
ANSWER_COLUMNS = {
    n: getattr(Participant, f"q{n}") for n in range(1, QUESTION_COUNT + 1)
}

# A participant can only answer while their survey is open.
OPEN_STATUSES = ("not_started", "in_progress")


class SQLStore:
    def create_participants(self, count: int) -> list[tuple[str, str]]:
        return models.create_participants(count)

    def find_by_code(self, code: str) -> Participant | None:
        return Participant.find_by_code(code)

    def get_participant(self, participant_id: str) -> Participant | None:
        return db.session.get(Participant, participant_id)

    def get_answers(self, participant_id: str) -> dict[int, int]:
        participant = self.get_participant(participant_id)
        if participant is None:
            return {}
        answers = {}
        for number in ANSWER_COLUMNS:
            score = getattr(participant, f"q{number}")
            if score is not None:
                answers[number] = score
        return answers

    def save_answer(
        self, participant_id: str, question_number: int, score: int
    ) -> bool:
        result = db.session.execute(
            update(Participant)
            .where(
                Participant.id == participant_id,
                Participant.status.in_(OPEN_STATUSES),
            )
            .values(
                {
                    ANSWER_COLUMNS[question_number]: score,
                    Participant.status: "in_progress",
                }
            )
        )
        db.session.commit()
        return result.rowcount == 1

    def submit(self, participant_id: str) -> bool:
        every_question_answered = [
            column.is_not(None) for column in ANSWER_COLUMNS.values()
        ]
        result = db.session.execute(
            update(Participant)
            .where(
                Participant.id == participant_id,
                Participant.status == "in_progress",
                *every_question_answered,
            )
            .values(status="completed")
        )
        db.session.commit()
        return result.rowcount == 1


def store():
    return current_app.extensions["participant_store"]


def create_participants(count: int) -> list[tuple[str, str]]:
    """Create participants and return (id, code) pairs. Codes are only available here."""
    return store().create_participants(count)


def create_test_participant() -> str:
    """Make a participant for the development login. Returns their ID."""
    participant_id, _code = create_participants(1)[0]
    return participant_id


def find_by_code(code: str):
    """Return the participant with this access code, or None."""
    return store().find_by_code(code)


def get_participant(participant_id: str):
    """Return the participant, or None. It has an id and a status."""
    return store().get_participant(participant_id)


def get_answers(participant_id: str) -> dict[int, int]:
    """Return the answers given so far, for example {1: 7, 2: 8}."""
    return store().get_answers(participant_id)


def save_answer(participant_id: str, question_number: int, score: int) -> bool:
    """Save or replace an answer. Returns False if the survey is no longer open."""
    return store().save_answer(participant_id, question_number, score)


def submit(participant_id: str) -> bool:
    """Mark the survey as completed. Returns False unless every question is
    answered and the participant hasn't already submitted."""
    return store().submit(participant_id)
