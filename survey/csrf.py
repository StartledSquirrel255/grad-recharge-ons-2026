"""Protection against cross-site request forgery (CSRF).

Without it, another website could make a signed-in participant's browser
submit one of our forms, for example to save an answer or submit the survey.

Every form includes a hidden "csrf_token" field. The same token is kept in the
participant's session cookie, which other websites can't read. A POST request
whose token doesn't match is refused.

The check is on in the app. It is off for tests (TESTING=True) unless
CSRF_ENABLED is set, so the other tests don't need to send a token. The tests
in test_session_hygiene.py turn it on.
"""

import hmac
import secrets

from flask import current_app, render_template, request, session

FIELD_NAME = "csrf_token"
SESSION_KEY = "csrf_token"


def csrf_token() -> str:
    """The token for this session. It is made the first time a form needs it."""
    if SESSION_KEY not in session:
        session[SESSION_KEY] = secrets.token_urlsafe(32)
    return session[SESSION_KEY]


def is_enabled() -> bool:
    enabled = current_app.config.get("CSRF_ENABLED")
    if enabled is None:
        return not current_app.testing
    return bool(enabled)


def check_token():
    """Run before every request. Refuse a POST without the right token."""
    if request.method != "POST" or not is_enabled():
        return None
    expected = session.get(SESSION_KEY)
    sent = request.form.get(FIELD_NAME, "")
    if expected and hmac.compare_digest(expected, sent):
        return None
    current_app.logger.info("Form refused: missing or wrong CSRF token")
    return render_template("form_expired.html"), 400


def init_app(app) -> None:
    app.before_request(check_token)
    app.jinja_env.globals["csrf_token"] = csrf_token
