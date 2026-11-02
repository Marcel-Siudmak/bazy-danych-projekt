from flask import Blueprint, render_template

magazyn_bp = Blueprint("magazyn", __name__)

@magazyn_bp.route("/")
def index():
    return render_template("magazyn/czesci_lista.html")
