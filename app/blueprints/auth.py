import re
from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload
from werkzeug.security import generate_password_hash

from app.auth_utils import wyciagnij_blad_db
from app.extensions import db
from app.models.auth import Uzytkownik
from app.models.klienci import Klient

auth_bp = Blueprint("auth", __name__)


def _bezpieczny_redirect(target: str | None) -> str:
    if target:
        parsed = urlparse(target)
        if not parsed.netloc and not parsed.scheme and target.startswith("/"):
            return target
    return url_for("main.index")


def _norm_telefon(val: str) -> str:
    return re.sub(r"[^0-9]", "", val or "")


def _znajdz_uzytkownika_lub_klienta(identyfikator: str):
    user = db.session.execute(
        db.select(Uzytkownik).filter_by(login=identyfikator)
    ).scalars().first()
    if user is not None:
        return ("user", user)

    norm = _norm_telefon(identyfikator)
    if len(norm) >= 7:
        klient = db.session.execute(
            db.select(Klient)
            .options(joinedload(Klient.uzytkownik))
            .filter(func.regexp_replace(Klient.telefon, "[^0-9]", "", "g") == norm)
        ).scalars().first()
        if klient is not None:
            if klient.uzytkownik is not None:
                return ("user", klient.uzytkownik)
            return ("nowy_klient", klient)

    return (None, None)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        session.pop("auth_flow", None)
        return redirect(url_for("main.index"))

    if request.method == "GET":
        if request.args.get("reset") == "1":
            session.pop("auth_flow", None)
            return redirect(url_for("auth.login"))
        flow = session.get("auth_flow") or {"krok": "identyfikator"}
        krok = flow.get("krok", "identyfikator")
        next_url = request.args.get("next") or flow.get("next") or ""
        return render_template("auth/login.html", krok=krok, flow=flow, next_url=next_url)

    krok = request.form.get("krok", "identyfikator").strip()

    if krok == "identyfikator":
        identyfikator = request.form.get("identyfikator", "").strip()
        next_url = request.form.get("next", "").strip() or request.args.get("next") or ""
        if not identyfikator:
            session.pop("auth_flow", None)
            flash("Podaj login lub numer telefonu.", "error")
            return redirect(url_for("auth.login"))

        typ, obiekt = _znajdz_uzytkownika_lub_klienta(identyfikator)
        if typ == "user":
            if not obiekt.aktywny:
                session.pop("auth_flow", None)
                flash("To konto zostało dezaktywowane. Skontaktuj się z administratorem.", "error")
                return redirect(url_for("auth.login"))
            session["auth_flow"] = {
                "krok": "haslo",
                "user_id": obiekt.id,
                "etykieta": identyfikator,
                "next": next_url,
            }
            return redirect(url_for("auth.login"))

        if typ == "nowy_klient":
            session["auth_flow"] = {
                "krok": "kod_sms",
                "klient_id": obiekt.id,
                "telefon": obiekt.telefon,
                "next": next_url,
            }
            flash(
                f"Na numer {obiekt.telefon} wysłano kod weryfikacyjny (tryb testowy: wpisz dowolny kod).",
                "info",
            )
            return redirect(url_for("auth.login"))

        session.pop("auth_flow", None)
        flash("Nie znaleziono konta o podanym loginie ani klienta o tym numerze telefonu.", "error")
        return redirect(url_for("auth.login"))

    if krok == "kod_sms":
        flow = session.get("auth_flow") or {}
        if flow.get("krok") != "kod_sms":
            session.pop("auth_flow", None)
            return redirect(url_for("auth.login"))

        kod = request.form.get("kod", "").strip()
        if not kod:
            flash("Wpisz kod weryfikacyjny.", "error")
            return redirect(url_for("auth.login"))

        flow["krok"] = "ustaw_konto"
        session["auth_flow"] = flow
        flash("Kod zweryfikowany. Ustaw swój login oraz hasło.", "info")
        return redirect(url_for("auth.login"))

    if krok == "ustaw_konto":
        flow = session.get("auth_flow") or {}
        if flow.get("krok") != "ustaw_konto":
            session.pop("auth_flow", None)
            return redirect(url_for("auth.login"))

        klient = db.session.get(Klient, flow.get("klient_id"))
        if klient is None:
            session.pop("auth_flow", None)
            flash("Nie znaleziono rekordu klienta. Spróbuj ponownie.", "error")
            return redirect(url_for("auth.login"))
        if klient.uzytkownik is not None:
            session.pop("auth_flow", None)
            flash("To konto zostało już aktywowane. Zaloguj się swoim loginem lub numerem telefonu.", "warning")
            return redirect(url_for("auth.login"))

        nowy_login = request.form.get("nowy_login", "").strip()
        nowe_haslo = request.form.get("nowe_haslo", "")
        if not nowy_login or not nowe_haslo:
            flash("Podaj login oraz hasło.", "error")
            return redirect(url_for("auth.login"))

        zajety = db.session.execute(
            db.select(Uzytkownik.id).filter_by(login=nowy_login)
        ).first()
        if zajety is not None:
            flash("Ten login jest już zajęty. Wybierz inny.", "error")
            return redirect(url_for("auth.login"))

        try:
            nowy_user = Uzytkownik(
                login=nowy_login,
                haslo_hash=generate_password_hash(nowe_haslo),
                rola="klient",
                klient_id=klient.id,
                pracownik_id=None,
                aktywny=True,
            )
            db.session.add(nowy_user)
            db.session.commit()
        except SQLAlchemyError as exc:
            db.session.rollback()
            flash(f"Błąd tworzenia konta: {wyciagnij_blad_db(exc)}", "error")
            return redirect(url_for("auth.login"))

        next_url = flow.get("next")
        session.pop("auth_flow", None)
        login_user(nowy_user)
        flash(
            f"Konto „{nowy_user.login}” zostało utworzone! Możesz teraz logować się loginem lub numerem telefonu {klient.telefon}.",
            "success",
        )
        return redirect(_bezpieczny_redirect(next_url))

    if krok == "haslo":
        flow = session.get("auth_flow") or {}
        if flow.get("krok") != "haslo":
            session.pop("auth_flow", None)
            return redirect(url_for("auth.login"))

        user = db.session.get(Uzytkownik, flow.get("user_id"))
        if user is None or not user.aktywny:
            session.pop("auth_flow", None)
            flash("Konto nie istnieje lub zostało dezaktywowane.", "error")
            return redirect(url_for("auth.login"))

        haslo_val = request.form.get("haslo", "")
        if not haslo_val or not user.sprawdz_haslo(haslo_val):
            flash("Nieprawidłowe hasło.", "error")
            return redirect(url_for("auth.login"))

        next_url = flow.get("next")
        session.pop("auth_flow", None)
        login_user(user)
        flash(f"Zalogowano jako {user.login} ({user.etykieta_roli}).", "success")
        return redirect(_bezpieczny_redirect(next_url))

    session.pop("auth_flow", None)
    return redirect(url_for("auth.login"))


@auth_bp.route("/logout", methods=["GET", "POST"])
@login_required
def logout():
    session.pop("auth_flow", None)
    logout_user()
    flash("Wylogowano pomyślnie.", "info")
    return redirect(url_for("auth.login"))
