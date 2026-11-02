from flask import Blueprint, render_template

logistyka_bp = Blueprint("logistyka", __name__)

@logistyka_bp.route("/")
def index():
    return render_template("logistyka/dostawy_lista.html")
