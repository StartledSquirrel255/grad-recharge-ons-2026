"""Participants stored in Amazon DynamoDB, for running on AWS.

The app uses this store instead of the SQL database when DYNAMODB_TABLE is
set (see create_app). It keeps the same data as the Participant model in
models.py, one item per participant:

- id: a random ID, the table's key. It is not linked to any name or email.
- code_hash: the hash of the access code. The code itself is never stored.
  Sign-in finds a participant through the "code_hash" index.
- q1 to q4: the answers, 0 to 10. Missing until answered.
- status: not_started, in_progress, completed or revoked.
- delete_after: when DynamoDB's time to live (TTL) feature deletes the item,
  in seconds since 1970. Only set when SURVEY_CLOSES_AT is set: it is 12
  months after the survey closes.

The "only while the survey is open" rules are DynamoDB conditional updates,
so two requests at the same time can't both change a finished survey.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import boto3
from botocore.exceptions import ClientError

from survey.models import generate_code, hash_code

CODE_HASH_INDEX = "code_hash"
RETENTION = timedelta(days=365)
OPEN_STATUSES = ("not_started", "in_progress")


@dataclass
class ParticipantRecord:
    id: str
    status: str
    answers: dict[int, int] = field(default_factory=dict)


def create_table(client, table_name: str) -> None:
    """Make the participants table, with the code_hash index and TTL turned on.

    In production the table is made by the infrastructure code. This is for
    tests and for trying the app with DynamoDB Local.
    """
    client.create_table(
        TableName=table_name,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            {"AttributeName": "id", "AttributeType": "S"},
            {"AttributeName": "code_hash", "AttributeType": "S"},
        ],
        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
        GlobalSecondaryIndexes=[
            {
                "IndexName": CODE_HASH_INDEX,
                "KeySchema": [{"AttributeName": "code_hash", "KeyType": "HASH"}],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )
    client.get_waiter("table_exists").wait(TableName=table_name)
    client.update_time_to_live(
        TableName=table_name,
        TimeToLiveSpecification={"Enabled": True, "AttributeName": "delete_after"},
    )


class DynamoDBStore:
    def __init__(
        self,
        table_name: str,
        question_count: int,
        closes_at: datetime | None = None,
        region_name: str | None = None,
        endpoint_url: str | None = None,
    ):
        resource = boto3.resource(
            "dynamodb", region_name=region_name, endpoint_url=endpoint_url
        )
        self.table = resource.Table(table_name)
        self.question_numbers = range(1, question_count + 1)
        self.delete_after = (
            int((closes_at + RETENTION).timestamp()) if closes_at else None
        )

    def create_participants(self, count: int) -> list[tuple[str, str]]:
        created = []
        with self.table.batch_writer() as batch:
            for _ in range(count):
                code = generate_code()
                item = {
                    "id": str(uuid.uuid4()),
                    "code_hash": hash_code(code),
                    "status": "not_started",
                }
                if self.delete_after is not None:
                    item["delete_after"] = self.delete_after
                batch.put_item(Item=item)
                created.append((item["id"], code))
        return created

    def find_by_code(self, code: str) -> ParticipantRecord | None:
        result = self.table.query(
            IndexName=CODE_HASH_INDEX,
            KeyConditionExpression="code_hash = :code_hash",
            ExpressionAttributeValues={":code_hash": hash_code(code)},
        )
        items = result["Items"]
        return self.to_record(items[0]) if items else None

    def get_participant(self, participant_id: str) -> ParticipantRecord | None:
        result = self.table.get_item(Key={"id": participant_id}, ConsistentRead=True)
        item = result.get("Item")
        return self.to_record(item) if item else None

    def get_answers(self, participant_id: str) -> dict[int, int]:
        participant = self.get_participant(participant_id)
        return participant.answers if participant else {}

    def save_answer(
        self, participant_id: str, question_number: int, score: int
    ) -> bool:
        return self.update_if(
            participant_id,
            update="SET #answer = :score, #status = :in_progress",
            condition="attribute_exists(id) AND #status IN (:not_started, :in_progress)",
            names={"#answer": f"q{question_number}", "#status": "status"},
            values={
                ":score": score,
                ":not_started": "not_started",
                ":in_progress": "in_progress",
            },
        )

    def submit(self, participant_id: str) -> bool:
        every_question_answered = " AND ".join(
            f"attribute_exists(q{number})" for number in self.question_numbers
        )
        return self.update_if(
            participant_id,
            update="SET #status = :completed",
            condition=f"#status = :in_progress AND {every_question_answered}",
            names={"#status": "status"},
            values={":completed": "completed", ":in_progress": "in_progress"},
        )

    def update_if(self, participant_id, update, condition, names, values) -> bool:
        """Run an update only if the condition holds. Returns False if it didn't."""
        try:
            self.table.update_item(
                Key={"id": participant_id},
                UpdateExpression=update,
                ConditionExpression=condition,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise
        return True

    def to_record(self, item: dict) -> ParticipantRecord:
        answers = {
            number: int(item[f"q{number}"])
            for number in self.question_numbers
            if f"q{number}" in item
        }
        return ParticipantRecord(id=item["id"], status=item["status"], answers=answers)
