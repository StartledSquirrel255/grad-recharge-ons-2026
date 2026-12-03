from flask import Blueprint, redirect, render_template, request, session, url_for

from survey.models import Participant

bp = Blueprint("survey", __name__)

# The same message for a wrong, used-up or revoked code, so the page
# doesn't tell anyone which codes exist.
CODE_NOT_RECOGNISED = "Access code not recognised. Check you have entered it correctly."


@bp.get("/")
def index():
    # The sign-in page is the first page of the service.
    return redirect(url_for("survey.sign_in"))


def sign_in_with_code(code: str) -> str | None:
    """Sign the participant in. Returns an error message, or None if it worked."""
    if not code:
        return "Enter an access code"
    participant = Participant.find_by_code(code)
    if participant is None or participant.status == "revoked":
        return CODE_NOT_RECOGNISED
    # Start a fresh session, so nothing from an earlier visit carries over.
    session.clear()
    session["participant_id"] = participant.id
    return None


@bp.route("/sign-in", methods=["GET", "POST"])
def sign_in():
    error = None
    if request.method == "POST":
        error = sign_in_with_code(request.form.get("access-code", "").strip())
        if error is None:
            # The questionnaire sends a finished participant to the
            # confirmation page, so they can't take the survey again.
            return redirect(url_for("questionnaire.intro"))
    return render_template("sign_in.html", error=error), (400 if error else 200)


@bp.get("/start")
def start():
    """The sign-in link from the invitation, for example /start?code=K7QF-9XM2-PT4H."""
    error = sign_in_with_code(request.args.get("code", "").strip())
    if error is None:
        # Redirect, so the code doesn't stay in the address bar or browser history.
        return redirect(url_for("questionnaire.intro"))
    return render_template("sign_in.html", error=error), 400
