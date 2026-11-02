from flask import Blueprint, render_template

organizacja_bp = Blueprint("organizacja", __name__)

@organizacja_bp.route("/")
def index():
    return render_template("organizacja/serwisy.html")
