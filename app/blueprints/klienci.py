import re

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.auth_utils import wyciagnij_blad_db, wymaga_uprawnienia
from app.extensions import db
from app.models.klienci import Klient, Pojazd

klienci_bp = Blueprint("klienci", __name__)


def _norm_telefon(tel: str) -> str:
    return re.sub(r"[^0-9]", "", tel or "")


@klienci_bp.route("/")
@wymaga_uprawnienia("moze_zarzadzac_klientami")
def index():
    q = request.args.get("q", "").strip()
    stmt = (
        db.select(Klient)
        .options(joinedload(Klient.zlecenia), joinedload(Klient.uzytkownik))
        .order_by(Klient.id)
    )
    if q:
        pattern = f"%{q}%"
        stmt = stmt.filter(
            or_(
                Klient.imie.ilike(pattern),
                Klient.nazwisko.ilike(pattern),
                Klient.firma_nazwa.ilike(pattern),
                Klient.nip.ilike(pattern),
                Klient.telefon.ilike(pattern),
            )
        )
    klienci = db.session.execute(stmt).unique().scalars().all()
    return render_template("klienci/klienci_lista.html", klienci=klienci, q=q)


@klienci_bp.route("/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_zarzadzac_klientami")
def dodaj_klienta():
    imie = request.form.get("imie", "").strip() or None
    nazwisko = request.form.get("nazwisko", "").strip() or None
    firma_nazwa = request.form.get("firma_nazwa", "").strip() or None
    nip = request.form.get("nip", "").strip() or None
    telefon = request.form.get("telefon", "").strip()
    email = request.form.get("email", "").strip() or None

    if not telefon:
        flash("Telefon kontaktowy jest wymagany.", "error")
        return redirect(url_for("klienci.index"))

    if len(telefon) > 20:
        flash("Numer telefonu może mieć maksymalnie 20 znaków.", "error")
        return redirect(url_for("klienci.index"))

    norm_tel = _norm_telefon(telefon)
    if len(norm_tel) < 7:
        flash("Podaj poprawny numer telefonu (co najmniej 7 cyfr).", "error")
        return redirect(url_for("klienci.index"))

    if not firma_nazwa and not (imie and nazwisko):
        flash("Dla osoby prywatnej podaj imię i nazwisko, a dla firmy — nazwę firmy.", "error")
        return redirect(url_for("klienci.index"))

    if (imie and not nazwisko) or (nazwisko and not imie):
        if not firma_nazwa:
            flash("Podaj zarówno imię, jak i nazwisko osoby prywatnej.", "error")
            return redirect(url_for("klienci.index"))

    istniejacy_tel = db.session.execute(
        db.select(Klient.id).filter(
            func.regexp_replace(Klient.telefon, "[^0-9]", "", "g") == norm_tel
        )
    ).first()
    if istniejacy_tel is not None:
        flash("Klient z tym numerem telefonu już istnieje w systemie.", "error")
        return redirect(url_for("klienci.index"))

    try:
        nowy = Klient(
            imie=imie,
            nazwisko=nazwisko,
            firma_nazwa=firma_nazwa,
            nip=nip,
            telefon=telefon,
            email=email,
        )
        db.session.add(nowy)
        db.session.commit()
        flash(
            f"Dodano klienta: {nowy.pelna_nazwa}. "
            f"Klient może samodzielnie aktywować konto przy pierwszym logowaniu numerem {nowy.telefon}.",
            "success",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd zapisu klienta: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("klienci.index"))


@klienci_bp.route("/<int:klient_id>/telefon", methods=["POST"])
@wymaga_uprawnienia("moze_zarzadzac_klientami")
def zmien_telefon(klient_id: int):
    klient = db.session.get(Klient, klient_id)
    if klient is None:
        abort(404)

    telefon = request.form.get("telefon", "").strip()
    if not telefon:
        flash("Numer telefonu nie może być pusty.", "error")
        return redirect(url_for("klienci.index"))
    if len(telefon) > 20:
        flash("Numer telefonu może mieć maksymalnie 20 znaków.", "error")
        return redirect(url_for("klienci.index"))

    norm_tel = _norm_telefon(telefon)
    if len(norm_tel) < 7:
        flash("Podaj poprawny numer telefonu (co najmniej 7 cyfr).", "error")
        return redirect(url_for("klienci.index"))

    kolizja = db.session.execute(
        db.select(Klient.id).filter(
            Klient.id != klient_id,
            func.regexp_replace(Klient.telefon, "[^0-9]", "", "g") == norm_tel,
        )
    ).first()
    if kolizja is not None:
        flash("Inny klient w systemie posiada już ten numer telefonu.", "error")
        return redirect(url_for("klienci.index"))

    try:
        klient.telefon = telefon
        db.session.commit()
        flash(f"Zaktualizowano numer telefonu klienta {klient.pelna_nazwa}: {telefon}.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd aktualizacji numeru telefonu: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("klienci.index"))


@klienci_bp.route("/pojazdy")
@wymaga_uprawnienia("moze_zarzadzac_klientami")
def pojazdy():
    q = request.args.get("q", "").strip()
    stmt = (
        db.select(Pojazd)
        .options(joinedload(Pojazd.zlecenia))
        .order_by(Pojazd.id)
    )
    if q:
        pattern = f"%{q}%"
        stmt = stmt.filter(
            or_(
                Pojazd.vin.ilike(pattern),
                Pojazd.nr_rejestracyjny.ilike(pattern),
                Pojazd.marka.ilike(pattern),
                Pojazd.model.ilike(pattern),
            )
        )
    lista_pojazdow = db.session.execute(stmt).unique().scalars().all()
    return render_template(
        "klienci/pojazdy_lista.html",
        pojazdy=lista_pojazdow,
        q=q,
    )


@klienci_bp.route("/pojazdy/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_zarzadzac_klientami")
def dodaj_pojazd():
    try:
        rok_produkcji = int(request.form.get("rok_produkcji", ""))
    except ValueError:
        flash("Nieprawidłowy rok produkcji.", "error")
        return redirect(url_for("klienci.pojazdy"))

    vin = request.form.get("vin", "").strip().upper()
    nr_rejestracyjny = request.form.get("nr_rejestracyjny", "").strip().upper()
    marka = request.form.get("marka", "").strip()
    model = request.form.get("model", "").strip()
    kod_silnika = request.form.get("kod_silnika", "").strip() or None
    pojemnosc_raw = request.form.get("pojemnosc_cm3", "").strip()
    pojemnosc_cm3 = None
    if pojemnosc_raw:
        try:
            pojemnosc_cm3 = int(pojemnosc_raw)
        except ValueError:
            flash("Pojemność silnika musi być liczbą całkowitą.", "error")
            return redirect(url_for("klienci.pojazdy"))

    if len(vin) != 17:
        flash("Numer VIN musi składać się dokładnie z 17 znaków.", "error")
        return redirect(url_for("klienci.pojazdy"))

    if not nr_rejestracyjny or not marka or not model:
        flash("Nr rejestracyjny, marka i model są wymagane.", "error")
        return redirect(url_for("klienci.pojazdy"))

    istniejacy = db.session.execute(
        db.select(Pojazd).filter_by(vin=vin)
    ).scalars().first()
    if istniejacy is not None:
        flash(
            f"Pojazd o numerze VIN {vin} już istnieje w bazie ({istniejacy.marka} {istniejacy.model}, "
            f"{istniejacy.nr_rejestracyjny}). Numer rejestracyjny możesz zaktualizować przy otwieraniu zlecenia.",
            "warning",
        )
        return redirect(url_for("klienci.pojazdy", q=vin))

    try:
        pojazd = Pojazd(
            vin=vin,
            nr_rejestracyjny=nr_rejestracyjny,
            marka=marka,
            model=model,
            rok_produkcji=rok_produkcji,
            kod_silnika=kod_silnika,
            pojemnosc_cm3=pojemnosc_cm3,
        )
        db.session.add(pojazd)
        db.session.commit()
        flash(f"Zarejestrowano pojazd {pojazd.marka} {pojazd.model} ({pojazd.nr_rejestracyjny}).", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd zapisu pojazdu: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("klienci.pojazdy"))
