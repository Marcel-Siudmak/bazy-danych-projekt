from flask import Blueprint, render_template

zlecenia_bp = Blueprint("zlecenia", __name__)

@zlecenia_bp.route("/")
def index():
    return render_template("zlecenia/zlecenia_lista.html")
