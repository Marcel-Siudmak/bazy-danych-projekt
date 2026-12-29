from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import or_, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.auth_utils import (
    domyslny_pracownik_serwisu,
    wyciagnij_blad_db,
    wymaga_uprawnienia,
)
from app.extensions import db
from app.models.logistyka import (
    Dostawa,
    DostawaPozycja,
    Dostawca,
    PrzesuniecieMagazynowe,
    PrzesuniecieMagazynowePozycja,
)
from app.models.magazyn import Czesc, MagazynStan
from app.models.organizacja import Serwis

logistyka_bp = Blueprint("logistyka", __name__)


def _bezpieczny_next(fallback_url: str) -> str:
    cel = request.form.get("next", "").strip()
    if cel.endswith("?"):
        cel = cel[:-1]
    if cel.startswith("/") and not cel.startswith("//"):
        return cel
    return fallback_url


@logistyka_bp.route("/")
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def index():
    stmt = (
        db.select(Dostawa)
        .options(
            joinedload(Dostawa.dostawca),
            joinedload(Dostawa.serwis),
            joinedload(Dostawa.pozycje).joinedload(DostawaPozycja.czesc),
        )
        .order_by(Dostawa.id.desc())
    )
    if not current_user.czy_admin:
        stmt = stmt.filter(Dostawa.serwis_id == current_user.aktywny_serwis_id)
    dostawy = db.session.execute(stmt).unique().scalars().all()
    dostawcy = db.session.execute(db.select(Dostawca).order_by(Dostawca.nazwa)).scalars().all()
    serwisy = db.session.execute(db.select(Serwis).order_by(Serwis.id)).scalars().all()
    czesci = db.session.execute(db.select(Czesc).order_by(Czesc.nazwa)).scalars().all()
    return render_template(
        "logistyka/dostawy_lista.html",
        dostawy=dostawy,
        dostawcy=dostawcy,
        serwisy=serwisy,
        czesci=czesci,
    )


@logistyka_bp.route("/dostawy/nowa", methods=["POST"])
@wymaga_uprawnienia("moze_zarzadzac_logistyka")
def nowa_dostawa():
    try:
        dostawca_id = int(request.form.get("dostawca_id", ""))
        czesc_id = int(request.form.get("czesc_id", ""))
        ilosc = Decimal(request.form.get("ilosc_zamowiona", "").strip())
        cena_netto = Decimal(request.form.get("cena_zakupu_netto", "").strip())
    except (ValueError, InvalidOperation):
        flash("Nieprawidłowe parametry zamówienia dostawy.", "error")
        return redirect(url_for("logistyka.index"))

    if current_user.czy_admin:
        try:
            serwis_id = int(request.form.get("serwis_id", ""))
        except ValueError:
            flash("Wybierz placówkę docelową.", "error")
            return redirect(url_for("logistyka.index"))
    else:
        serwis_id = current_user.aktywny_serwis_id

    if ilosc <= 0 or cena_netto < 0:
        flash("Ilość musi być dodatnia, a cena nieujemna.", "error")
        return redirect(url_for("logistyka.index"))

    nr_faktury = request.form.get("nr_faktury_dostawcy", "").strip() or None

    try:
        dostawa = Dostawa(
            dostawca_id=dostawca_id,
            serwis_id=serwis_id,
            nr_faktury_dostawcy=nr_faktury,
            status="zamowione",
        )
        db.session.add(dostawa)
        db.session.flush()
        db.session.add(
            DostawaPozycja(
                dostawa_id=dostawa.id,
                czesc_id=czesc_id,
                ilosc_zamowiona=ilosc,
                ilosc_przyjeta=Decimal("0"),
                cena_zakupu_netto=cena_netto,
            )
        )
        db.session.commit()
        flash(f"Utworzono zamówienie dostawy #{dostawa.id}.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd tworzenia dostawy: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("logistyka.index"))


@logistyka_bp.route("/dostawy/<int:dostawa_id>/pozycja", methods=["POST"])
@wymaga_uprawnienia("moze_zarzadzac_logistyka")
def dodaj_pozycje_dostawy(dostawa_id: int):
    dostawa = db.session.get(Dostawa, dostawa_id)
    if dostawa is None:
        abort(404)

    if not current_user.czy_admin and current_user.aktywny_serwis_id != dostawa.serwis_id:
        abort(403)

    if dostawa.status in ("przyjete_calkowicie", "anulowane"):
        flash("Nie można dopisywać pozycji do przyjętej lub anulowanej dostawy.", "error")
        return redirect(url_for("logistyka.index"))

    try:
        czesc_id = int(request.form.get("czesc_id", ""))
        ilosc = Decimal(request.form.get("ilosc_zamowiona", "").strip())
        cena_netto = Decimal(request.form.get("cena_zakupu_netto", "").strip())
    except (ValueError, InvalidOperation):
        flash("Nieprawidłowe dane pozycji dostawy.", "error")
        return redirect(url_for("logistyka.index"))

    if ilosc <= 0 or cena_netto < 0:
        flash("Ilość musi być dodatnia, a cena nieujemna.", "error")
        return redirect(url_for("logistyka.index"))

    try:
        db.session.add(
            DostawaPozycja(
                dostawa_id=dostawa.id,
                czesc_id=czesc_id,
                ilosc_zamowiona=ilosc,
                ilosc_przyjeta=Decimal("0"),
                cena_zakupu_netto=cena_netto,
            )
        )
        db.session.commit()
        flash(f"Dopisano pozycję do dostawy #{dostawa.id}.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd dopisywania pozycji: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("logistyka.index"))


@logistyka_bp.route("/dostawcy")
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def dostawcy():
    lista_dostawcow = db.session.execute(
        db.select(Dostawca)
        .options(joinedload(Dostawca.dostawy))
        .order_by(Dostawca.nazwa)
    ).unique().scalars().all()
    statystyki = {}
    for d in lista_dostawcow:
        widoczne = (
            d.dostawy
            if current_user.czy_admin
            else [dos for dos in d.dostawy if dos.serwis_id == current_user.aktywny_serwis_id]
        )
        statystyki[d.id] = {
            "aktywne": sum(1 for x in widoczne if x.status in ("zamowione", "w_transporcie", "przyjete_czesciowo")),
            "przyjete": sum(1 for x in widoczne if x.status == "przyjete_calkowicie"),
        }
    return render_template(
        "logistyka/dostawcy_lista.html",
        dostawcy=lista_dostawcow,
        statystyki=statystyki,
    )


def _waliduj_dane_dostawcy():
    nazwa = request.form.get("nazwa", "").strip()
    nip = request.form.get("nip", "").strip()
    telefon = request.form.get("telefon", "").strip()
    email = request.form.get("email", "").strip() or None
    termin_raw = request.form.get("termin_platnosci_dni", "").strip()

    if not nazwa or len(nazwa) > 100:
        return None, "Nazwa dostawcy jest wymagana (maks. 100 znaków)."
    if not nip or len(nip) > 15:
        return None, "NIP dostawcy jest wymagany (maks. 15 znaków)."
    if not telefon or len(telefon) > 20:
        return None, "Telefon dostawcy jest wymagany (maks. 20 znaków)."
    if email is not None and len(email) > 100:
        return None, "Email dostawcy może mieć maks. 100 znaków."

    try:
        termin = int(termin_raw) if termin_raw else 14
    except ValueError:
        return None, "Termin płatności musi być liczbą całkowitą (dni)."
    if termin < 0:
        return None, "Termin płatności nie może być ujemny."

    return {
        "nazwa": nazwa,
        "nip": nip,
        "telefon": telefon,
        "email": email,
        "termin_platnosci_dni": termin,
    }, None


@logistyka_bp.route("/dostawcy/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def dodaj_dostawce():
    dane, blad = _waliduj_dane_dostawcy()
    if blad:
        flash(blad, "error")
        return redirect(url_for("logistyka.dostawcy"))

    try:
        nowy = Dostawca(**dane)
        db.session.add(nowy)
        db.session.commit()
        flash(f"Dodano nowego dostawcę: {nowy.nazwa}.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd dodawania dostawcy: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("logistyka.dostawcy"))


@logistyka_bp.route("/dostawcy/<int:dostawca_id>/edytuj", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def edytuj_dostawce(dostawca_id: int):
    dostawca = db.session.get(Dostawca, dostawca_id)
    if dostawca is None:
        abort(404)

    dane, blad = _waliduj_dane_dostawcy()
    if blad:
        flash(blad, "error")
        return redirect(url_for("logistyka.dostawcy"))

    try:
        dostawca.nazwa = dane["nazwa"]
        dostawca.nip = dane["nip"]
        dostawca.telefon = dane["telefon"]
        dostawca.email = dane["email"]
        dostawca.termin_platnosci_dni = dane["termin_platnosci_dni"]
        db.session.commit()
        flash(f"Zaktualizowano dane dostawcy: {dostawca.nazwa}.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd aktualizacji dostawcy: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("logistyka.dostawcy"))


@logistyka_bp.route("/dostawy/<int:dostawa_id>/przyjmij", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def przyjmij_dostawe(dostawa_id: int):
    dostawa = db.session.get(Dostawa, dostawa_id)
    if dostawa is None:
        abort(404)

    if not current_user.czy_admin and current_user.aktywny_serwis_id != dostawa.serwis_id:
        abort(403)

    try:
        db.session.execute(
            text("CALL sp_przyjmij_dostawe(:dostawa_id)"),
            {"dostawa_id": dostawa_id},
        )
        db.session.commit()
        flash(
            f"Przyjęto dostawę #{dostawa_id} przez procedurę PostgreSQL sp_przyjmij_dostawe — stany magazynowe zostały zaktualizowane.",
            "success",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd przyjmowania dostawy (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(_bezpieczny_next(url_for("logistyka.index")))


@logistyka_bp.route("/przesuniecia")
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def przesuniecia():
    stmt = (
        db.select(PrzesuniecieMagazynowe)
        .options(
            joinedload(PrzesuniecieMagazynowe.serwis_zrodlowy),
            joinedload(PrzesuniecieMagazynowe.serwis_docelowy),
            joinedload(PrzesuniecieMagazynowe.pracownik_wydajacy),
            joinedload(PrzesuniecieMagazynowe.pracownik_odbierajacy),
            joinedload(PrzesuniecieMagazynowe.pozycje).joinedload(
                PrzesuniecieMagazynowePozycja.czesc
            ),
        )
        .order_by(PrzesuniecieMagazynowe.id.desc())
    )
    if not current_user.czy_admin:
        sid = current_user.aktywny_serwis_id
        stmt = stmt.filter(
            or_(
                PrzesuniecieMagazynowe.serwis_zrodlowy_id == sid,
                PrzesuniecieMagazynowe.serwis_docelowy_id == sid,
            )
        )
    lista_mm = db.session.execute(stmt).unique().scalars().all()
    serwisy = db.session.execute(db.select(Serwis).order_by(Serwis.id)).scalars().all()
    czesci = db.session.execute(db.select(Czesc).order_by(Czesc.nazwa)).scalars().all()
    return render_template(
        "logistyka/przesuniecia_lista.html",
        przesuniecia=lista_mm,
        serwisy=serwisy,
        czesci=czesci,
    )


@logistyka_bp.route("/przesuniecia/wyslij", methods=["POST"])
@wymaga_uprawnienia("moze_zarzadzac_logistyka")
def wyslij_mm():
    try:
        serwis_docelowy_id = int(request.form.get("serwis_docelowy_id", ""))
        czesc_id = int(request.form.get("czesc_id", ""))
        ilosc = Decimal(request.form.get("ilosc", "").strip())
    except (ValueError, InvalidOperation):
        flash("Nieprawidłowe dane przesunięcia MM.", "error")
        return redirect(url_for("logistyka.przesuniecia"))

    if current_user.czy_admin:
        try:
            serwis_zrodlowy_id = int(request.form.get("serwis_zrodlowy_id", ""))
        except ValueError:
            flash("Wybierz placówkę źródłową.", "error")
            return redirect(url_for("logistyka.przesuniecia"))
        pracownik_id = domyslny_pracownik_serwisu(serwis_zrodlowy_id)
    else:
        serwis_zrodlowy_id = current_user.aktywny_serwis_id
        pracownik_id = current_user.pracownik_id

    if pracownik_id is None:
        flash("Brak pracownika przypisanego do placówki źródłowej.", "error")
        return redirect(url_for("logistyka.przesuniecia"))

    try:
        db.session.execute(
            text(
                """
                CALL sp_wyslij_przesuniecie_mm(
                    :src_id, :dst_id, :prac_id, :czesc_id, :ilosc
                )
                """
            ),
            {
                "src_id": serwis_zrodlowy_id,
                "dst_id": serwis_docelowy_id,
                "prac_id": pracownik_id,
                "czesc_id": czesc_id,
                "ilosc": ilosc,
            },
        )
        db.session.commit()
        flash(
            "Wysłano przesunięcie MM (procedura sp_wyslij_przesuniecie_mm). "
            "Towar został zdjęty z magazynu źródłowego i ma status „w drodze”.",
            "success",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd wysyłki MM (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("logistyka.przesuniecia"))


@logistyka_bp.route("/przesuniecia/<int:przesuniecie_id>/odbierz", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def odbierz_mm(przesuniecie_id: int):
    mm = db.session.get(PrzesuniecieMagazynowe, przesuniecie_id)
    if mm is None:
        abort(404)

    if not current_user.czy_admin and current_user.aktywny_serwis_id != mm.serwis_docelowy_id:
        abort(403)

    pracownik_id = (
        domyslny_pracownik_serwisu(mm.serwis_docelowy_id)
        if current_user.czy_admin
        else current_user.pracownik_id
    )
    if pracownik_id is None:
        flash("Brak pracownika w placówce docelowej.", "error")
        return redirect(url_for("logistyka.przesuniecia"))

    try:
        db.session.execute(
            text("CALL sp_odbierz_przesuniecie_mm(:mm_id, :prac_id)"),
            {"mm_id": przesuniecie_id, "prac_id": pracownik_id},
        )
        db.session.commit()
        flash(
            f"Odebrano przesunięcie MM #{przesuniecie_id} (procedura sp_odbierz_przesuniecie_mm) — "
            "towar został doliczony do magazynu docelowego.",
            "success",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd odbioru MM (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(_bezpieczny_next(url_for("logistyka.przesuniecia")))


@logistyka_bp.route("/przesuniecia/<int:przesuniecie_id>/odrzuc", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def odrzuc_mm(przesuniecie_id: int):
    mm = db.session.get(PrzesuniecieMagazynowe, przesuniecie_id)
    if mm is None:
        abort(404)

    if not current_user.czy_admin and current_user.aktywny_serwis_id != mm.serwis_docelowy_id:
        abort(403)

    pracownik_id = (
        domyslny_pracownik_serwisu(mm.serwis_docelowy_id)
        if current_user.czy_admin
        else current_user.pracownik_id
    )
    if pracownik_id is None:
        flash("Brak pracownika w placówce docelowej.", "error")
        return redirect(url_for("logistyka.przesuniecia"))

    try:
        db.session.execute(
            text("CALL sp_odrzuc_przesuniecie_mm(:mm_id, :prac_id)"),
            {"mm_id": przesuniecie_id, "prac_id": pracownik_id},
        )
        db.session.commit()
        flash(
            f"Odrzucono przesunięcie MM #{przesuniecie_id} (procedura sp_odrzuc_przesuniecie_mm) — "
            "towar wrócił na magazyn źródłowy.",
            "success",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd odrzucania MM (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(_bezpieczny_next(url_for("logistyka.przesuniecia")))
