"""The same survey journey, with participants kept in DynamoDB.

moto stands in for DynamoDB, so these tests need no AWS account and no network.
"""

from datetime import UTC, datetime

import boto3
import pytest
from moto import mock_aws

from survey import create_app, responses
from survey.dynamodb_store import create_table
from survey.models import hash_code

TABLE = "participants"
CLOSES_AT = "2027-02-11T17:00:00+00:00"


@pytest.fixture
def dynamodb(monkeypatch):
    # Fake credentials, so boto3 can never reach a real AWS account.
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        client = boto3.client("dynamodb", region_name="eu-west-2")
        create_table(client, TABLE)
        yield boto3.resource("dynamodb", region_name="eu-west-2").Table(TABLE)


@pytest.fixture
def app(dynamodb):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test",
            "DYNAMODB_TABLE": TABLE,
            "SURVEY_CLOSES_AT": CLOSES_AT,
        }
    )


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def code(app) -> str:
    with app.app_context():
        _participant_id, code = responses.create_participants(1)[0]
    return code


def sign_in(client, code) -> str:
    client.post("/sign-in", data={"access-code": code})
    with client.session_transaction() as session:
        return session["participant_id"]


def answer_all(client, scores=(7, 8, 6, 2)):
    for number, score in enumerate(scores, start=1):
        client.post(f"/survey/question/{number}", data={"score": str(score)})


def test_the_app_uses_dynamodb_when_a_table_is_set(app):
    assert type(app.extensions["participant_store"]).__name__ == "DynamoDBStore"


def test_a_participant_signs_in_answers_and_submits(client, app, dynamodb, code):
    participant_id = sign_in(client, code)
    answer_all(client)
    response = client.post("/survey/check-answers")

    assert response.location == "/survey/complete"
    item = dynamodb.get_item(Key={"id": participant_id})["Item"]
    assert item["status"] == "completed"
    assert [int(item[f"q{n}"]) for n in range(1, 5)] == [7, 8, 6, 2]


def test_a_finished_participant_is_locked_out(client, app, code):
    participant_id = sign_in(client, code)
    answer_all(client)
    client.post("/survey/check-answers")

    assert client.get("/survey/question/1").location == "/survey/complete"
    with app.app_context():
        assert responses.save_answer(participant_id, 1, 0) is False
        assert responses.submit(participant_id) is False
        assert responses.get_answers(participant_id)[1] == 7


def test_a_survey_cant_be_submitted_with_a_missing_answer(client, app, code):
    participant_id = sign_in(client, code)
    client.post("/survey/question/1", data={"score": "5"})

    with app.app_context():
        assert responses.submit(participant_id) is False
        assert responses.get_participant(participant_id).status == "in_progress"


def test_a_participant_resumes_where_they_left_off(client, app, code):
    participant_id = sign_in(client, code)
    client.post("/survey/question/1", data={"score": "5"})
    client.post("/survey/question/2", data={"score": "0"})

    with app.app_context():
        assert responses.get_answers(participant_id) == {1: 5, 2: 0}


def test_a_revoked_code_is_not_recognised(client, dynamodb, code):
    dynamodb.update_item(
        Key={"id": participant_id_for(dynamodb, code)},
        UpdateExpression="SET #status = :revoked",
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={":revoked": "revoked"},
    )

    page = client.post("/sign-in", data={"access-code": code}).get_data(as_text=True)
    assert "Access code not recognised" in page


def test_an_unknown_participant_has_no_answers_and_cant_save(app):
    with app.app_context():
        assert responses.get_participant("no-such-id") is None
        assert responses.get_answers("no-such-id") == {}
        assert responses.save_answer("no-such-id", 1, 5) is False


def test_only_a_random_id_a_hash_and_scores_are_stored(app, dynamodb):
    with app.app_context():
        created = responses.create_participants(3)

    items = dynamodb.scan()["Items"]
    assert {key for item in items for key in item} == {
        "id",
        "code_hash",
        "status",
        "delete_after",
    }
    stored = " ".join(str(value) for item in items for value in item.values())
    for _id, code in created:
        assert code not in stored
        assert code.replace("-", "") not in stored


def test_items_are_deleted_12_months_after_the_survey_closes(app, dynamodb):
    with app.app_context():
        responses.create_participants(1)

    item = dynamodb.scan()["Items"][0]
    deleted_at = datetime.fromtimestamp(int(item["delete_after"]), UTC)
    assert deleted_at == datetime(2028, 2, 11, 17, 0, tzinfo=UTC)


def test_items_have_no_delete_date_if_the_survey_has_no_closing_time(dynamodb):
    app = create_app({"TESTING": True, "SECRET_KEY": "test", "DYNAMODB_TABLE": TABLE})
    with app.app_context():
        responses.create_participants(1)

    assert "delete_after" not in dynamodb.scan()["Items"][0]


def participant_id_for(table, code) -> str:
    result = table.query(
        IndexName="code_hash",
        KeyConditionExpression="code_hash = :code_hash",
        ExpressionAttributeValues={":code_hash": hash_code(code)},
    )
    return result["Items"][0]["id"]
