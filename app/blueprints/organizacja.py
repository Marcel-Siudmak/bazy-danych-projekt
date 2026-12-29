from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload
from werkzeug.security import generate_password_hash

from app.auth_utils import wyciagnij_blad_db, wymaga_uprawnienia
from app.extensions import db
from app.models.auth import Uzytkownik
from app.models.organizacja import Pracownik, Serwis, Stanowisko

organizacja_bp = Blueprint("organizacja", __name__)


@organizacja_bp.route("/")
@wymaga_uprawnienia("moze_zarzadzac_placowkami")
def index():
    serwisy = db.session.execute(
        db.select(Serwis).options(joinedload(Serwis.pracownicy)).order_by(Serwis.id)
    ).unique().scalars().all()
    return render_template("organizacja/serwisy.html", serwisy=serwisy)


@organizacja_bp.route("/serwisy/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_zarzadzac_placowkami")
def dodaj_serwis():

    nazwa = request.form.get("nazwa", "").strip()
    miasto = request.form.get("miasto", "").strip()
    adres = request.form.get("adres", "").strip()
    telefon = request.form.get("telefon", "").strip()
    nip_filii = request.form.get("nip_filii", "").strip() or None

    if not nazwa or not miasto or not adres or not telefon:
        flash("Nazwa, miasto, adres i telefon są wymagane.", "error")
        return redirect(url_for("organizacja.index"))

    try:
        nowy = Serwis(
            nazwa=nazwa,
            miasto=miasto,
            adres=adres,
            telefon=telefon,
            nip_filii=nip_filii,
        )
        db.session.add(nowy)
        db.session.commit()
        flash(f"Dodano nową placówkę: {nowy.nazwa}.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd dodawania placówki: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("organizacja.index"))


@organizacja_bp.route("/pracownicy")
@wymaga_uprawnienia("moze_zarzadzac_organizacja")
def pracownicy():
    stmt = (
        db.select(Pracownik)
        .options(
            joinedload(Pracownik.serwis),
            joinedload(Pracownik.stanowisko),
            joinedload(Pracownik.uzytkownik),
        )
        .order_by(Pracownik.serwis_id, Pracownik.stanowisko_id, Pracownik.nazwisko)
    )
    if not current_user.czy_admin:
        stmt = stmt.filter(Pracownik.serwis_id == current_user.aktywny_serwis_id)
    lista = db.session.execute(stmt).unique().scalars().all()
    serwisy = db.session.execute(db.select(Serwis).order_by(Serwis.id)).scalars().all()
    stan_stmt = db.select(Stanowisko).order_by(Stanowisko.id)
    if not current_user.czy_admin:
        stan_stmt = stan_stmt.filter(Stanowisko.id != 1)
    stanowiska = db.session.execute(stan_stmt).scalars().all()
    return render_template(
        "organizacja/pracownicy.html",
        pracownicy=lista,
        serwisy=serwisy,
        stanowiska=stanowiska,
    )


@organizacja_bp.route("/pracownicy/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_zarzadzac_organizacja")
def dodaj_pracownika():
    if current_user.czy_admin:
        try:
            serwis_id = int(request.form.get("serwis_id", ""))
        except ValueError:
            flash("Wybierz placówkę.", "error")
            return redirect(url_for("organizacja.pracownicy"))
    else:
        serwis_id = current_user.aktywny_serwis_id

    try:
        stanowisko_id = int(request.form.get("stanowisko_id", ""))
        stawka = Decimal(request.form.get("stawka_godzinowa", "").strip())
    except (ValueError, InvalidOperation):
        flash("Nieprawidłowe stanowisko lub stawka godzinowa.", "error")
        return redirect(url_for("organizacja.pracownicy"))

    if not current_user.czy_admin and stanowisko_id == 1:
        abort(403)

    imie = request.form.get("imie", "").strip()
    nazwisko = request.form.get("nazwisko", "").strip()
    telefon = request.form.get("telefon", "").strip()
    email = request.form.get("email", "").strip() or None
    nowy_login = request.form.get("login", "").strip()
    nowe_haslo = request.form.get("haslo", "")

    if not imie or not nazwisko or not telefon or stawka < 0:
        flash("Imię, nazwisko, telefon i nieujemna stawka są wymagane.", "error")
        return redirect(url_for("organizacja.pracownicy"))

    if nowy_login and not nowe_haslo:
        flash("Aby utworzyć konto logowania, podaj również hasło.", "error")
        return redirect(url_for("organizacja.pracownicy"))

    try:
        pracownik = Pracownik(
            serwis_id=serwis_id,
            stanowisko_id=stanowisko_id,
            imie=imie,
            nazwisko=nazwisko,
            telefon=telefon,
            email=email,
            stawka_godzinowa=stawka,
        )
        db.session.add(pracownik)
        db.session.flush()

        if nowy_login:
            db.session.add(
                Uzytkownik(
                    login=nowy_login,
                    haslo_hash=generate_password_hash(nowe_haslo),
                    rola="admin" if stanowisko_id == 1 else "pracownik",
                    pracownik_id=pracownik.id,
                    klient_id=None,
                    aktywny=True,
                )
            )

        db.session.commit()
        kom = f"Dodano pracownika {pracownik.pelne_imie}."
        if nowy_login:
            kom += f" Utworzono konto logowania: {nowy_login}."
        flash(kom, "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd zapisu pracownika: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("organizacja.pracownicy"))


@organizacja_bp.route("/pracownicy/<int:pracownik_id>/edytuj", methods=["POST"])
@wymaga_uprawnienia("moze_zarzadzac_organizacja")
def edytuj_pracownika(pracownik_id: int):
    pracownik = (
        db.session.execute(
            db.select(Pracownik)
            .options(joinedload(Pracownik.uzytkownik))
            .filter_by(id=pracownik_id)
        )
        .unique()
        .scalars()
        .first()
    )
    if pracownik is None:
        abort(404)

    if not current_user.czy_admin:
        if pracownik.serwis_id != current_user.aktywny_serwis_id:
            abort(403)
        if pracownik.stanowisko_id == 1 or (
            pracownik.uzytkownik is not None and pracownik.uzytkownik.rola == "admin"
        ):
            abort(403)

    telefon = request.form.get("telefon", "").strip()
    email = request.form.get("email", "").strip() or None
    try:
        stanowisko_id = int(request.form.get("stanowisko_id", ""))
        stawka = Decimal(request.form.get("stawka_godzinowa", "").strip())
    except (ValueError, InvalidOperation):
        flash("Nieprawidłowe stanowisko lub stawka godzinowa.", "error")
        return redirect(url_for("organizacja.pracownicy"))

    if not current_user.czy_admin and stanowisko_id == 1:
        abort(403)

    if not telefon or len(telefon) > 20 or stawka < 0:
        flash("Telefon (maks. 20 znaków) i nieujemna stawka godzinowa są wymagane.", "error")
        return redirect(url_for("organizacja.pracownicy"))

    if db.session.get(Stanowisko, stanowisko_id) is None:
        flash("Wybrane stanowisko nie istnieje.", "error")
        return redirect(url_for("organizacja.pracownicy"))

    if pracownik.id == current_user.pracownik_id and stanowisko_id != pracownik.stanowisko_id:
        flash("Nie możesz zmienić własnego stanowiska.", "error")
        return redirect(url_for("organizacja.pracownicy"))

    try:
        pracownik.telefon = telefon
        pracownik.email = email
        pracownik.stanowisko_id = stanowisko_id
        pracownik.stawka_godzinowa = stawka

        if current_user.czy_admin and pracownik.uzytkownik is not None:
            pracownik.uzytkownik.rola = "admin" if stanowisko_id == 1 else "pracownik"

        db.session.commit()
        flash(f"Zaktualizowano dane pracownika {pracownik.pelne_imie}.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd aktualizacji pracownika: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("organizacja.pracownicy"))
