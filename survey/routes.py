from flask import Blueprint, render_template, request
bp = Blueprint("survey", __name__)


@bp.get("/")
def index():
    return render_template("index.html")


@bp.route("/sign-in", methods=["GET", "POST"])
def sign_in():
    error = None
    if request.method == "POST":
        code = request.form.get("access-code", "").strip()
        if not code:
            error = "Enter an access code"
        # TODO: check the code when the access code generation is merged.
    return render_template("sign_in.html", error=error), (400 if error else 200)
