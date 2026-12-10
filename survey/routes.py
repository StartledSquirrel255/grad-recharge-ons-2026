"""The sign-in pages. The sign-in logic is in auth.py."""

from flask import Blueprint, make_response, redirect, render_template, request, url_for

from survey import auth

bp = Blueprint("survey", __name__)


@bp.app_context_processor
def template_values():
    # Lets every page show a "Sign out" button when a participant is signed in.
    return {"signed_in": auth.is_signed_in()}


@bp.get("/")
def index():
    # The sign-in page is the first page of the service.
    return redirect(url_for("survey.sign_in"))


def sign_in_page(error: str | None = None, from_invitation: bool = False):
    page = render_template("sign_in.html", error=error, from_invitation=from_invitation)
    return auth.protect_page(make_response(page, 400 if error else 200))


@bp.route("/sign-in", methods=["GET", "POST"])
def sign_in():
    if request.method == "GET":
        return sign_in_page()

    result = auth.check_access_code(request.form.get("access-code"))
    if result.error:
        return sign_in_page(result.error)

    auth.sign_in(result.participant)
    # The questionnaire sends a finished participant to the confirmation page,
    # so they can't take the survey again.
    return auth.protect_page(redirect(url_for("questionnaire.intro")))


@bp.get("/start")
def start():
    """The sign-in link in the invitation email: /start#K7QF-9XM2-PT4H.

    The server never sees the code after the "#". This page loads a script that
    reads it and submits it to /sign-in. Without JavaScript, the participant
    sees the sign-in form and types the code.

    A code in the query string (/start?code=...) is ignored, so it can't be
    used to sign in.
    """
    return sign_in_page(from_invitation=True)


@bp.post("/sign-out")
def sign_out():
    auth.sign_out()
    return redirect(url_for("survey.sign_in"))


@bp.get("/sign-in/help")
def sign_in_help():
    return render_template("sign_in_help.html")
