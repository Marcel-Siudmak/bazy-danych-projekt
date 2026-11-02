from flask import Blueprint, render_template
from app.extensions import db
from app.models.klienci import Klient, Pojazd

klienci_bp = Blueprint("klienci", __name__)

@klienci_bp.route("/")
def index():
    klienci = db.session.execute(db.select(Klient)).scalars().all()
    pojazdy = db.session.execute(db.select(Pojazd)).scalars().all()
    return render_template("klienci/klienci_lista.html", klienci=klienci, pojazdy=pojazdy)
