"""Session hygiene: the session cookie, the session time limit, CSRF and signing out."""

import re
import time

import pytest
from itsdangerous import TimestampSigner

from survey import create_app
from survey.models import Participant, create_participants, db


def make_app(tmp_path, **settings):
    return create_app(
        {
            "SECRET_KEY": "test",
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + (tmp_path / "test.db").as_posix(),
            **settings,
        }
    )


@pytest.fixture
def csrf_app(tmp_path):
    """An app with the CSRF check on, as it is outside the tests."""
    return make_app(tmp_path, TESTING=True, CSRF_ENABLED=True, DEV_LOGIN=True)


def make_participant(app) -> tuple[str, str]:
    with app.app_context():
        return create_participants(1)[0]


def token_from(response) -> str:
    match = re.search(
        r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True)
    )
    assert match, "the page has no CSRF token"
    return match.group(1)


def sign_in(client, code) -> str:
    """Sign in through the form, with its token. Returns the next token."""
    token = token_from(client.get("/sign-in"))
    client.post("/sign-in", data={"access-code": code, "csrf_token": token})
    return token_from(client.get("/survey/question/1"))


def session_data(app, client) -> dict:
    cookie = client.get_cookie(app.config["SESSION_COOKIE_NAME"])
    return app.session_interface.get_signing_serializer(app).loads(cookie.value)


def minutes_later(monkeypatch, minutes):
    """Make the session cookie checks think it is this many minutes later."""
    monkeypatch.setattr(
        TimestampSigner, "get_timestamp", lambda self: int(time.time()) + minutes * 60
    )


# The session cookie


def test_the_session_cookie_is_secure_http_only_and_same_site(tmp_path):
    app = make_app(tmp_path)  # not TESTING and not --debug: as in production
    response = app.test_client().get("/sign-in", base_url="https://localhost")
    cookie = response.headers["Set-Cookie"]
    assert "Secure" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie


def test_the_secure_flag_is_off_with_debug_so_local_http_works(tmp_path):
    assert make_app(tmp_path, DEBUG=True).config["SESSION_COOKIE_SECURE"] is False


def test_the_secure_flag_can_be_set_explicitly(tmp_path):
    app = make_app(tmp_path, DEBUG=True, SESSION_COOKIE_SECURE=True)
    assert app.config["SESSION_COOKIE_SECURE"] is True


def test_the_session_holds_only_an_id_and_a_token(csrf_app):
    client = csrf_app.test_client()
    participant_id, code = make_participant(csrf_app)
    sign_in(client, code)

    data = session_data(csrf_app, client)
    # "_permanent" is Flask's own flag for the 30-minute time limit.
    assert set(data) == {"participant_id", "csrf_token", "_permanent"}
    assert data["participant_id"] == participant_id
    assert code not in str(data)


# The session time limit


def test_the_session_ends_after_30_minutes_without_a_page_view(csrf_app, monkeypatch):
    client = csrf_app.test_client()
    _, code = make_participant(csrf_app)
    sign_in(client, code)

    minutes_later(monkeypatch, 31)
    assert client.get("/survey/question/1").location == "/sign-in"


def test_each_page_view_starts_the_30_minutes_again(csrf_app, monkeypatch):
    client = csrf_app.test_client()
    _, code = make_participant(csrf_app)
    sign_in(client, code)

    minutes_later(monkeypatch, 20)
    assert client.get("/survey/question/1").status_code == 200
    minutes_later(monkeypatch, 40)  # 20 minutes after the last page view
    assert client.get("/survey/question/1").status_code == 200


def test_saved_answers_are_kept_when_the_session_ends(csrf_app, monkeypatch):
    client = csrf_app.test_client()
    participant_id, code = make_participant(csrf_app)
    token = sign_in(client, code)
    client.post("/survey/question/1", data={"score": "7", "csrf_token": token})

    minutes_later(monkeypatch, 31)
    assert client.get("/survey/").location == "/sign-in"
    with csrf_app.app_context():
        assert db.session.get(Participant, participant_id).q1 == 7


def test_a_copied_cookie_stops_working_after_the_time_limit(csrf_app, monkeypatch):
    client = csrf_app.test_client()
    _, code = make_participant(csrf_app)
    sign_in(client, code)
    copied = client.get_cookie(csrf_app.config["SESSION_COOKIE_NAME"]).value

    other = csrf_app.test_client()
    other.set_cookie(csrf_app.config["SESSION_COOKIE_NAME"], copied)
    assert other.get("/survey/question/1").status_code == 200
    minutes_later(monkeypatch, 31)
    assert other.get("/survey/question/1").location == "/sign-in"


# CSRF


def test_every_form_has_a_csrf_token(csrf_app):
    client = csrf_app.test_client()
    _, code = make_participant(csrf_app)
    pages = [client.get("/sign-in"), client.get("/start")]
    sign_in(client, code)
    pages.append(client.get("/survey/question/1"))
    for number in range(1, 5):
        client.post(
            f"/survey/question/{number}",
            data={
                "score": "5",
                "csrf_token": token_from(client.get(f"/survey/question/{number}")),
            },
        )
    pages.append(client.get("/survey/check-answers"))

    for page in pages:
        html = page.get_data(as_text=True)
        assert html.count("<form") == html.count('name="csrf_token"'), page.request.path


def test_sign_in_without_a_token_is_refused(csrf_app):
    client = csrf_app.test_client()
    _, code = make_participant(csrf_app)
    client.get("/sign-in")

    response = client.post("/sign-in", data={"access-code": code})

    assert response.status_code == 400
    assert "This page has expired" in response.get_data(as_text=True)
    assert client.get("/survey/").location == "/sign-in"


def test_an_answer_without_a_token_is_not_saved(csrf_app):
    client = csrf_app.test_client()
    participant_id, code = make_participant(csrf_app)
    sign_in(client, code)

    response = client.post("/survey/question/1", data={"score": "9"})

    assert response.status_code == 400
    with csrf_app.app_context():
        assert db.session.get(Participant, participant_id).q1 is None


def test_a_token_from_another_session_is_refused(csrf_app):
    attacker = csrf_app.test_client()
    attacker_token = token_from(attacker.get("/sign-in"))

    victim = csrf_app.test_client()
    participant_id, code = make_participant(csrf_app)
    sign_in(victim, code)

    response = victim.post(
        "/survey/question/1", data={"score": "0", "csrf_token": attacker_token}
    )

    assert response.status_code == 400
    with csrf_app.app_context():
        assert db.session.get(Participant, participant_id).q1 is None


def test_the_form_with_its_token_works(csrf_app):
    client = csrf_app.test_client()
    participant_id, code = make_participant(csrf_app)
    token = sign_in(client, code)

    response = client.post(
        "/survey/question/1", data={"score": "6", "csrf_token": token}
    )

    assert response.status_code == 302
    with csrf_app.app_context():
        assert db.session.get(Participant, participant_id).q1 == 6


def test_signing_out_needs_the_token(csrf_app):
    client = csrf_app.test_client()
    _, code = make_participant(csrf_app)
    token = sign_in(client, code)

    assert client.post("/sign-out").status_code == 400
    assert client.get("/survey/question/1").status_code == 200  # still signed in

    client.post("/sign-out", data={"csrf_token": token})
    assert client.get("/survey/question/1").location == "/sign-in"


def test_the_check_is_on_outside_tests(tmp_path):
    app = make_app(tmp_path)
    assert (
        app.test_client().post("/sign-in", data={"access-code": "x"}).status_code == 400
    )


# Signing out


def test_every_signed_in_page_has_a_sign_out_button(csrf_app):
    client = csrf_app.test_client()
    _, code = make_participant(csrf_app)
    sign_in(client, code)

    urls = [
        "/survey/",
        "/survey/question/1",
        "/privacy",
        "/cookies",
        "/accessibility-statement",
    ]
    pages = {url: client.get(url) for url in urls}
    for number in range(1, 5):
        token = token_from(client.get(f"/survey/question/{number}"))
        client.post(
            f"/survey/question/{number}", data={"score": "5", "csrf_token": token}
        )
    pages["/survey/check-answers"] = client.get("/survey/check-answers")
    client.post(
        "/survey/check-answers",
        data={"csrf_token": token_from(pages["/survey/check-answers"])},
    )
    pages["/survey/complete"] = client.get("/survey/complete")

    for url, response in pages.items():
        assert response.status_code == 200, url
        html = response.get_data(as_text=True)
        assert '<form method="post" action="/sign-out"' in html, (
            f"{url} has no Sign out"
        )
        assert "Sign out" in html, url
