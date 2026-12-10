import secrets
from pathlib import Path

from flask import Flask
from jinja2 import ChainableUndefined, ChoiceLoader, FileSystemLoader

DESIGN_SYSTEM_TEMPLATES = Path(__file__).parent / "design_system"


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        # Set FLASK_SECRET_KEY in any shared environment. Without it, a random
        # key is made at start-up, so sessions end when the app restarts.
        SECRET_KEY=secrets.token_hex(32),
        # The database. On your computer this is a file in the "instance" folder.
        SQLALCHEMY_DATABASE_URI="sqlite:///survey.db",
        # On AWS, set FLASK_DYNAMODB_TABLE to keep participants in DynamoDB
        # instead. See dynamodb_store.py.
        DYNAMODB_TABLE=None,
        DYNAMODB_REGION="eu-west-2",
        # Only for DynamoDB Local, for example http://localhost:8000.
        DYNAMODB_ENDPOINT_URL=None,
        # Set FLASK_DEV_LOGIN=1 to add a /dev/start link that signs in a new
        # test participant. Never set it outside development.
        DEV_LOGIN=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Opening and closing the survey. See window.py.
        SURVEY_OPEN=True,
        SURVEY_OPENS_AT=None,
        SURVEY_CLOSES_AT=None,
        # Facts for the privacy notice and accessibility statement (content.py).
        # Until they are set, the pages say they are still to be confirmed.
        DATA_CONTROLLER="The Office for National Statistics (ONS)",
        LAWFUL_BASIS=None,
        DATA_RETENTION=None,
        DATA_LOCATION=None,
        PRIVACY_CONTACT=None,
        ACCESSIBILITY_TESTED_ON=None,
        ACCESSIBILITY_STATEMENT_DATE="10 December 2026",
    )
    # Reads FLASK_* environment variables, for example FLASK_SECRET_KEY.
    app.config.from_prefixed_env()
    if config:
        app.config.update(config)

    from survey import window

    window.check_config(app.config)

    # The app's own templates come first. Then Jinja looks in the
    # ONS Design System templates, for example "components/button/_macro.njk".
    app.jinja_loader = ChoiceLoader(
        [app.jinja_loader, FileSystemLoader(DESIGN_SYSTEM_TEMPLATES)]
    )
    # The Design System macros read optional parameters that can be missing,
    # for example "params.button.url". ChainableUndefined lets them do this.
    app.jinja_env.undefined = ChainableUndefined
    app.jinja_env.trim_blocks = True
    app.jinja_env.lstrip_blocks = True

    from survey import cli, content, questionnaire, routes

    app.extensions["participant_store"] = make_participant_store(app)

    app.register_blueprint(routes.bp)
    app.register_blueprint(cli.bp)
    app.register_blueprint(content.bp)
    app.register_blueprint(questionnaire.bp)
    if app.config["DEV_LOGIN"]:
        app.register_blueprint(questionnaire.dev_bp)

    return app


def make_participant_store(app: Flask):
    """Keep participants in DynamoDB if DYNAMODB_TABLE is set, or else in the
    SQL database."""
    from survey.questions import QUESTION_COUNT
    from survey.responses import SQLStore

    if app.config["DYNAMODB_TABLE"]:
        from survey import window
        from survey.dynamodb_store import DynamoDBStore

        return DynamoDBStore(
            table_name=app.config["DYNAMODB_TABLE"],
            question_count=QUESTION_COUNT,
            closes_at=window.parse_time(app.config["SURVEY_CLOSES_AT"]),
            region_name=app.config["DYNAMODB_REGION"],
            endpoint_url=app.config["DYNAMODB_ENDPOINT_URL"],
        )

    from survey.models import db

    db.init_app(app)
    with app.app_context():
        db.create_all()
    return SQLStore()
