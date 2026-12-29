from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.auth_utils import (
    domyslny_pracownik_serwisu,
    wyciagnij_blad_db,
    wymaga_uprawnienia,
)
from app.extensions import db
from app.models.klienci import Klient, Pojazd
from app.models.magazyn import Czesc, MagazynStan
from app.models.organizacja import Pracownik, Serwis
from app.models.warsztat import (
    UslugaKatalog,
    Zlecenie,
    ZleceniePozycjaUslugi,
    ZlecenieUzytaCzesc,
)

zlecenia_bp = Blueprint("zlecenia", __name__)

WSZYSTKIE_STATUSY = [
    "przyjete",
    "do_akceptacji",
    "w_trakcie",
    "oczekuje_na_czesci",
    "gotowe",
    "wydane",
    "anulowane",
]


def _moze_modyfikowac_filie(serwis_id: int) -> bool:
    return current_user.czy_admin or current_user.aktywny_serwis_id == serwis_id


@zlecenia_bp.route("/")
@wymaga_uprawnienia("moze_przegladac_zlecenia")
def index():
    status_filtr = request.args.get("status", "").strip()
    pojazd_filtr = request.args.get("pojazd_id", "").strip()
    serwis_param = request.args.get("serwis", "").strip()

    if current_user.czy_admin:
        if not serwis_param:
            serwis_param = "all"
    else:
        serwis_param = str(current_user.aktywny_serwis_id)

    warunki = []
    params: dict = {}

    if not current_user.czy_admin:
        warunki.append("serwis_id = :serwis_id")
        params["serwis_id"] = current_user.aktywny_serwis_id
    elif serwis_param != "all":
        try:
            warunki.append("serwis_id = :serwis_id")
            params["serwis_id"] = int(serwis_param)
        except ValueError:
            serwis_param = "all"

    if status_filtr in WSZYSTKIE_STATUSY:
        warunki.append("status = :status")
        params["status"] = status_filtr
    else:
        status_filtr = ""

    if pojazd_filtr:
        try:
            warunki.append("pojazd_id = :pojazd_id")
            params["pojazd_id"] = int(pojazd_filtr)
        except ValueError:
            pojazd_filtr = ""

    where_sql = f"WHERE {' AND '.join(warunki)}" if warunki else ""
    zlecenia = db.session.execute(
        text(
            f"""
            SELECT *
              FROM v_podsumowanie_zlecen
              {where_sql}
             ORDER BY data_przyjecia DESC, zlecenie_id DESC
            """
        ),
        params,
    ).mappings().all()

    serwisy = db.session.execute(db.select(Serwis).order_by(Serwis.id)).scalars().all()
    pojazdy = db.session.execute(db.select(Pojazd).order_by(Pojazd.id)).scalars().all()
    klienci = db.session.execute(
        db.select(Klient).order_by(Klient.firma_nazwa, Klient.nazwisko, Klient.imie)
    ).scalars().all()

    ost_rows = db.session.execute(
        text(
            """
            SELECT DISTINCT ON (pojazd_id) pojazd_id, klient_id
              FROM zlecenia
             ORDER BY pojazd_id, data_przyjecia DESC, id DESC
            """
        )
    ).all()
    ostatni_klient_pojazdu = {r[0]: r[1] for r in ost_rows}

    pojazdy_json = [
        {
            "id": p.id,
            "nr_rej": p.nr_rejestracyjny,
            "vin": p.vin,
            "marka": p.marka,
            "model": p.model,
            "rok": p.rok_produkcji,
            "silnik": p.kod_silnika or "",
            "ostatni_klient_id": ostatni_klient_pojazdu.get(p.id),
        }
        for p in pojazdy
    ]
    klienci_json = [
        {
            "id": k.id,
            "nazwa": k.pelna_nazwa,
            "firma": k.firma_nazwa or "",
            "nip": k.nip or "",
            "telefon": k.telefon,
            "email": k.email or "",
        }
        for k in klienci
    ]

    return render_template(
        "zlecenia/zlecenia_lista.html",
        zlecenia=zlecenia,
        serwisy=serwisy,
        pojazdy=pojazdy,
        pojazdy_json=pojazdy_json,
        klienci_json=klienci_json,
        wszystkie_statusy=WSZYSTKIE_STATUSY,
        status_filtr=status_filtr,
        serwis_param=serwis_param,
        pojazd_filtr=pojazd_filtr,
    )


@zlecenia_bp.route("/nowe", methods=["POST"])
@wymaga_uprawnienia("moze_otwierac_zlecenia")
def nowe():
    try:
        pojazd_id = int(request.form.get("pojazd_id", ""))
        przebieg = int(request.form.get("przebieg_przy_przyjeciu", ""))
    except ValueError:
        flash("Nieprawidłowy pojazd lub przebieg.", "error")
        return redirect(url_for("zlecenia.index"))

    if przebieg < 0:
        flash("Przebieg nie może być ujemny.", "error")
        return redirect(url_for("zlecenia.index"))

    pojazd = db.session.get(Pojazd, pojazd_id)
    if pojazd is None:
        flash("Wybrany pojazd nie istnieje.", "error")
        return redirect(url_for("zlecenia.index"))

    klient_id_raw = request.form.get("klient_id", "").strip()
    try:
        klient_id = int(klient_id_raw)
    except ValueError:
        flash("Wybierz klienta zlecającego z listy.", "error")
        return redirect(url_for("zlecenia.index"))

    klient = db.session.get(Klient, klient_id)
    if klient is None:
        flash("Wybrany klient nie istnieje.", "error")
        return redirect(url_for("zlecenia.index"))

    nowy_nr_rej = request.form.get("nr_rejestracyjny", "").strip().upper()
    if nowy_nr_rej and len(nowy_nr_rej) > 10:
        flash("Numer rejestracyjny może mieć maksymalnie 10 znaków.", "error")
        return redirect(url_for("zlecenia.index"))

    if current_user.czy_admin:
        try:
            serwis_id = int(request.form.get("serwis_id", ""))
        except ValueError:
            flash("Wybierz placówkę serwisową.", "error")
            return redirect(url_for("zlecenia.index"))
        doradca_id = domyslny_pracownik_serwisu(serwis_id)
        if doradca_id is None:
            flash("Brak pracownika w wybranej placówce do przypisania jako doradca.", "error")
            return redirect(url_for("zlecenia.index"))
    else:
        serwis_id = current_user.aktywny_serwis_id
        doradca_id = current_user.pracownik_id

    opis_usterki = request.form.get("opis_usterki", "").strip() or None

    try:
        zmieniono_rej = False
        if nowy_nr_rej and nowy_nr_rej != pojazd.nr_rejestracyjny:
            pojazd.nr_rejestracyjny = nowy_nr_rej
            zmieniono_rej = True

        zlecenie = Zlecenie(
            pojazd_id=pojazd.id,
            klient_id=klient.id,
            serwis_id=serwis_id,
            doradca_id=doradca_id,
            przebieg_przy_przyjeciu=przebieg,
            status="przyjete",
            kosztorys_zatwierdzony=False,
            opis_usterki=opis_usterki,
        )
        db.session.add(zlecenie)
        db.session.commit()
        info_rej = (
            f" Zaktualizowano numer rejestracyjny na {pojazd.nr_rejestracyjny}."
            if zmieniono_rej
            else ""
        )
        flash(
            f"Otwarto nowe zlecenie #{zlecenie.id} dla pojazdu {pojazd.nr_rejestracyjny}.{info_rej} "
            f"Zleceniodawca kontrolujący kosztorys: {klient.pelna_nazwa}. "
            "Teraz mechanik może dodać planowane usługi i części do kosztorysu.",
            "success",
        )
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie.id))
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd tworzenia zlecenia: {wyciagnij_blad_db(exc)}", "error")
        return redirect(url_for("zlecenia.index"))


@zlecenia_bp.route("/<int:zlecenie_id>")
@wymaga_uprawnienia("moze_przegladac_zlecenia")
def szczegoly(zlecenie_id: int):
    zlecenie = db.session.execute(
        db.select(Zlecenie)
        .options(
            joinedload(Zlecenie.pozycje_uslug).joinedload(ZleceniePozycjaUslugi.usluga),
            joinedload(Zlecenie.pozycje_uslug).joinedload(ZleceniePozycjaUslugi.mechanik),
            joinedload(Zlecenie.uzyte_czesci).joinedload(ZlecenieUzytaCzesc.czesc),
            joinedload(Zlecenie.uzyte_czesci).joinedload(ZlecenieUzytaCzesc.przesuniecie),
            joinedload(Zlecenie.uzyte_czesci).joinedload(ZlecenieUzytaCzesc.dostawa),
        )
        .filter_by(id=zlecenie_id)
    ).unique().scalars().first()

    if zlecenie is None:
        abort(404)

    ta_sama_filia = _moze_modyfikowac_filie(zlecenie.serwis_id)
    if not ta_sama_filia:
        abort(403)

    podsumowanie = db.session.execute(
        text("SELECT * FROM v_podsumowanie_zlecen WHERE zlecenie_id = :zid"),
        {"zid": zlecenie_id},
    ).mappings().first()

    uslugi_katalog = db.session.execute(
        db.select(UslugaKatalog).order_by(UslugaKatalog.nazwa)
    ).scalars().all()
    komp_ids = db.session.execute(
        text("SELECT czesc_id FROM fn_czesci_kompatybilne_z_pojazdem(:pid)"),
        {"pid": zlecenie.pojazd_id},
    ).scalars().all()
    czesci_katalog = (
        db.session.execute(
            db.select(Czesc)
            .options(joinedload(Czesc.kategoria))
            .filter(Czesc.id.in_(komp_ids))
            .order_by(Czesc.nazwa)
        )
        .unique()
        .scalars()
        .all()
        if komp_ids
        else []
    )
    mechanicy = db.session.execute(
        db.select(Pracownik)
        .filter_by(serwis_id=zlecenie.serwis_id, stanowisko_id=4)
        .order_by(Pracownik.nazwisko, Pracownik.imie)
    ).scalars().all()

    stany_rows = db.session.execute(
        db.select(MagazynStan).filter_by(serwis_id=zlecenie.serwis_id)
    ).scalars().all()
    stany_filii: dict[int, Decimal] = {row.czesc_id: row.ilosc for row in stany_rows}

    czesci_kompatybilne_json = [
        {
            "id": cz.id,
            "nazwa": cz.nazwa,
            "kod_producenta": cz.kod_producenta,
            "kod_oem": cz.kod_oem or "",
            "kategoria": cz.kategoria.nazwa,
            "jm": cz.jednostka_miary or "szt",
            "stan_lokalny": float(stany_filii.get(cz.id, 0)),
            "cena": (
                f"{cz.cena_sprzedazy_brutto:.2f} zł"
                if current_user.moze_widziec_finanse_zlecenia
                else None
            ),
        }
        for cz in czesci_katalog
    ]

    zamkniete = zlecenie.status in ("wydane", "anulowane")
    istniejace_uslugi_ids = {u.usluga_id for u in zlecenie.pozycje_uslug}
    duplikat_uslugi = None
    dup_session = session.get("duplikat_uslugi")
    if isinstance(dup_session, dict) and dup_session.get("zlecenie_id") == zlecenie_id:
        duplikat_uslugi = session.pop("duplikat_uslugi", None)

    return render_template(
        "zlecenia/zlecenie_szczegoly.html",
        zlecenie=zlecenie,
        podsumowanie=podsumowanie,
        uslugi_katalog=uslugi_katalog,
        czesci_katalog=czesci_katalog,
        czesci_kompatybilne_json=czesci_kompatybilne_json,
        mechanicy=mechanicy,
        stany_filii=stany_filii,
        ta_sama_filia=ta_sama_filia,
        zamkniete=zamkniete,
        istniejace_uslugi_ids=istniejace_uslugi_ids,
        duplikat_uslugi=duplikat_uslugi,
    )


@zlecenia_bp.route("/<int:zlecenie_id>/wyslij-kosztorys", methods=["POST"])
@wymaga_uprawnienia("moze_edytowac_naprawe")
def wyslij_kosztorys(zlecenie_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    try:
        db.session.execute(text("CALL sp_wyslij_kosztorys(:zid)"), {"zid": zlecenie_id})
        db.session.commit()
        flash("Kosztorys został wysłany do akceptacji klienta.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd wysyłania kosztorysu (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))


@zlecenia_bp.route("/<int:zlecenie_id>/zatwierdz-kosztorys", methods=["POST"])
@wymaga_uprawnienia("moze_wydawac_zlecenie")
def zatwierdz_kosztorys(zlecenie_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    try:
        db.session.execute(text("CALL sp_zatwierdz_kosztorys(:zid)"), {"zid": zlecenie_id})
        db.session.commit()
        db.session.refresh(zlecenie)
        if zlecenie.status == "oczekuje_na_czesci":
            flash(
                "Kosztorys został zatwierdzony. Brakujące części zostały automatycznie zamówione do magazynu "
                "(przesunięcie MM lub dostawa od hurtowni).",
                "warning",
            )
        else:
            flash("Kosztorys został zatwierdzony w imieniu klienta. Mechanik może realizować naprawę i pobierać części z magazynu.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd zatwierdzania kosztorysu (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))


@zlecenia_bp.route("/<int:zlecenie_id>/odrzuc-propozycje", methods=["POST"])
@wymaga_uprawnienia("moze_wydawac_zlecenie")
def odrzuc_propozycje(zlecenie_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    try:
        db.session.execute(text("CALL sp_odrzuc_propozycje(:zid)"), {"zid": zlecenie_id})
        db.session.commit()
        flash(
            "Odrzucono niezatwierdzone dodatkowe propozycje — dotychczasowa naprawa jest kontynuowana.",
            "info",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd odrzucania propozycji (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))


@zlecenia_bp.route("/<int:zlecenie_id>/wydaj", methods=["POST"])
@wymaga_uprawnienia("moze_wydawac_zlecenie")
def wydaj_pojazd(zlecenie_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    try:
        db.session.execute(text("CALL sp_wydaj_zlecenie(:zid)"), {"zid": zlecenie_id})
        db.session.commit()
        flash(f"Zlecenie #{zlecenie_id} zostało zamknięte — pojazd wydany klientowi.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd wydawania pojazdu (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))


@zlecenia_bp.route("/<int:zlecenie_id>/anuluj", methods=["POST"])
@wymaga_uprawnienia("moze_wydawac_zlecenie")
def anuluj_zlecenie(zlecenie_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    try:
        db.session.execute(text("CALL sp_anuluj_zlecenie(:zid)"), {"zid": zlecenie_id})
        db.session.commit()
        flash(
            f"Zlecenie #{zlecenie_id} zostało anulowane. "
            "Ewentualne pobrane wcześniej części zostały automatycznie zwrócone na magazyn filii.",
            "info",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd anulowania zlecenia (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))


@zlecenia_bp.route("/<int:zlecenie_id>/uslugi/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_edytowac_naprawe")
def dodaj_usluge(zlecenie_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    try:
        usluga_id = int(request.form.get("usluga_id", ""))
    except ValueError:
        flash("Wybierz poprawną usługę z katalogu.", "error")
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))

    usluga = db.session.get(UslugaKatalog, usluga_id)
    if usluga is None:
        flash("Nie znaleziono wybranej usługi.", "error")
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))

    cena_raw = request.form.get("cena", "").strip()
    plan_rbg_raw = request.form.get("planowane_rbg", "").strip()
    mechanik_raw = request.form.get("mechanik_id", "").strip()

    try:
        cena = (
            usluga.cena_bazowa_robocizny
            if (current_user.czy_mechanik or not cena_raw)
            else Decimal(cena_raw)
        )
        planowane_rbg = (
            Decimal(plan_rbg_raw)
            if plan_rbg_raw
            else (usluga.domyslny_czas_rbg or Decimal("1.00"))
        )
    except InvalidOperation:
        flash("Nieprawidłowy format ceny lub planowanych RBG.", "error")
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))

    mechanik_id = None
    if mechanik_raw:
        try:
            mechanik_id = int(mechanik_raw)
        except ValueError:
            flash("Wybierz poprawnego mechanika.", "error")
            return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))
        mechanik = db.session.execute(
            db.select(Pracownik).filter_by(
                id=mechanik_id,
                serwis_id=zlecenie.serwis_id,
                stanowisko_id=4,
            )
        ).scalars().first()
        if mechanik is None:
            flash("Wybrany pracownik nie jest mechanikiem tej placówki.", "error")
            return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))
    elif (
        current_user.czy_mechanik
        and current_user.pracownik_id is not None
        and current_user.aktywny_serwis_id == zlecenie.serwis_id
    ):
        mechanik_id = current_user.pracownik_id

    istnieje_duplikat = (
        db.session.execute(
            db.select(ZleceniePozycjaUslugi.id).filter_by(
                zlecenie_id=zlecenie_id,
                usluga_id=usluga.id,
            )
        ).first()
        is not None
    )
    potwierdz_duplikat = request.form.get("potwierdz_duplikat") == "1"

    if istnieje_duplikat and not potwierdz_duplikat:
        session["duplikat_uslugi"] = {
            "zlecenie_id": zlecenie_id,
            "usluga_id": usluga.id,
            "usluga_nazwa": usluga.nazwa,
            "planowane_rbg": str(planowane_rbg),
            "cena": str(cena),
            "mechanik_id": mechanik_id,
        }
        flash(
            f"Uwaga: usługa „{usluga.nazwa}” jest już dodana do tego zlecenia. "
            "Potwierdź poniżej, jeśli chcesz dodać ją ponownie.",
            "warning",
        )
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))

    bylo_zatwierdzone = bool(zlecenie.kosztorys_zatwierdzony)
    try:
        pozycja = ZleceniePozycjaUslugi(
            zlecenie_id=zlecenie.id,
            usluga_id=usluga.id,
            mechanik_id=mechanik_id,
            zastosowana_cena_robocizny=cena,
            planowane_rbg=planowane_rbg,
            przepracowane_rbg=Decimal("0.00"),
            wykonana=False,
            zatwierdzona=False,
        )
        db.session.add(pozycja)
        db.session.commit()
        if bylo_zatwierdzone:
            flash(
                f"Dodano nową propozycję usługi „{usluga.nazwa}” ({planowane_rbg} RBG). "
                "Status zlecenia automatycznie zmienił się na „Do akceptacji klienta”.",
                "warning",
            )
        else:
            flash(f"Dodano planowaną usługę „{usluga.nazwa}” (plan: {planowane_rbg} RBG).", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd dodawania usługi (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))


@zlecenia_bp.route("/<int:zlecenie_id>/uslugi/<int:pozycja_id>/wykonaj", methods=["POST"])
@wymaga_uprawnienia("moze_edytowac_naprawe")
def oznacz_usluge_wykonana(zlecenie_id: int, pozycja_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    pozycja = db.session.execute(
        db.select(ZleceniePozycjaUslugi).filter_by(id=pozycja_id, zlecenie_id=zlecenie_id)
    ).scalars().first()
    if pozycja is None:
        abort(404)

    if request.form.get("cofnij") == "1":
        try:
            pozycja.wykonana = False
            pozycja.przepracowane_rbg = Decimal("0.00")
            db.session.commit()
            flash("Cofnięto status usługi na „planowana” — status zlecenia został automatycznie przeliczony.", "info")
        except SQLAlchemyError as exc:
            db.session.rollback()
            flash(f"Błąd aktualizacji usługi (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))

    rbg_raw = request.form.get("przepracowane_rbg", "").strip()
    try:
        realne_rbg = Decimal(rbg_raw) if rbg_raw else pozycja.planowane_rbg
    except InvalidOperation:
        flash("Podaj poprawną liczbę przepracowanych roboczogodzin.", "error")
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))

    try:
        pozycja.przepracowane_rbg = realne_rbg
        pozycja.wykonana = True
        if current_user.czy_mechanik and current_user.pracownik_id is not None:
            pozycja.mechanik_id = current_user.pracownik_id
        db.session.commit()
        flash(
            f"Oznaczono usługę jako wykonaną ({realne_rbg} RBG). "
            "Status zlecenia został automatycznie przeliczony.",
            "success",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Operacja odrzucona przez PostgreSQL: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))


@zlecenia_bp.route("/<int:zlecenie_id>/uslugi/<int:pozycja_id>/usun", methods=["POST"])
@wymaga_uprawnienia("moze_edytowac_naprawe")
def usun_usluge(zlecenie_id: int, pozycja_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    pozycja = db.session.execute(
        db.select(ZleceniePozycjaUslugi).filter_by(id=pozycja_id, zlecenie_id=zlecenie_id)
    ).scalars().first()
    if pozycja is None:
        abort(404)

    try:
        db.session.delete(pozycja)
        db.session.commit()
        flash("Usunięto pozycję usługi ze zlecenia.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd usuwania usługi (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))


@zlecenia_bp.route("/<int:zlecenie_id>/czesci/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_edytowac_naprawe")
def dodaj_czesc(zlecenie_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    try:
        czesc_id = int(request.form.get("czesc_id", ""))
    except ValueError:
        flash("Wybierz poprawną część.", "error")
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))

    czesc = db.session.get(Czesc, czesc_id)
    if czesc is None:
        flash("Nie znaleziono wybranej części.", "error")
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))

    komp_ids = set(
        db.session.execute(
            text("SELECT czesc_id FROM fn_czesci_kompatybilne_z_pojazdem(:pid)"),
            {"pid": zlecenie.pojazd_id},
        ).scalars().all()
    )
    if czesc.id not in komp_ids:
        flash(
            f"Część „{czesc.nazwa}” nie jest kompatybilna z pojazdem "
            f"{zlecenie.pojazd.marka} {zlecenie.pojazd.model} "
            f"({zlecenie.pojazd.kod_silnika or 'brak kodu silnika'}).",
            "error",
        )
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))

    try:
        ilosc = Decimal(request.form.get("ilosc", "1").strip())
        cena_raw = request.form.get("cena", "").strip()
        cena = (
            czesc.cena_sprzedazy_brutto
            if (current_user.czy_mechanik or not cena_raw)
            else Decimal(cena_raw)
        )
    except InvalidOperation:
        flash("Nieprawidłowy format ilości lub ceny.", "error")
        return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))

    bylo_zatwierdzone = bool(zlecenie.kosztorys_zatwierdzony)
    try:
        pozycja = ZlecenieUzytaCzesc(
            zlecenie_id=zlecenie.id,
            czesc_id=czesc.id,
            ilosc=ilosc,
            cena_sprzedazy_jednostkowa=cena,
            status="planowana",
            zatwierdzona=False,
        )
        db.session.add(pozycja)
        db.session.commit()
        if bylo_zatwierdzone:
            flash(
                f"Dodano nową propozycję części „{czesc.nazwa}” ({ilosc} {czesc.jednostka_miary}). "
                "Status zlecenia automatycznie zmienił się na „Do akceptacji klienta”.",
                "warning",
            )
        else:
            flash(
                f"Dodano planowaną część „{czesc.nazwa}” ({ilosc} {czesc.jednostka_miary}). "
                "Nie została jeszcze pobrana z magazynu.",
                "success",
            )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Operacja odrzucona przez PostgreSQL: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))


@zlecenia_bp.route("/<int:zlecenie_id>/czesci/<int:pozycja_id>/pobierz", methods=["POST"])
@wymaga_uprawnienia("moze_edytowac_naprawe")
def pobierz_lub_zamow_czesc(zlecenie_id: int, pozycja_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    pozycja = db.session.execute(
        db.select(ZlecenieUzytaCzesc).filter_by(id=pozycja_id, zlecenie_id=zlecenie_id)
    ).scalars().first()
    if pozycja is None:
        abort(404)

    try:
        komunikat = db.session.execute(
            text("SELECT fn_pobierz_czesc_z_magazynu(:poz_id)"),
            {"poz_id": pozycja_id},
        ).scalar()
        db.session.commit()
        flash(komunikat, "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Operacja odrzucona przez PostgreSQL: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))


@zlecenia_bp.route("/<int:zlecenie_id>/czesci/<int:pozycja_id>/usun", methods=["POST"])
@wymaga_uprawnienia("moze_edytowac_naprawe")
def usun_czesc(zlecenie_id: int, pozycja_id: int):
    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if not _moze_modyfikowac_filie(zlecenie.serwis_id):
        abort(403)

    pozycja = db.session.execute(
        db.select(ZlecenieUzytaCzesc).filter_by(id=pozycja_id, zlecenie_id=zlecenie_id)
    ).scalars().first()
    if pozycja is None:
        abort(404)

    byla_pobrana = pozycja.status == "pobrana"
    try:
        db.session.delete(pozycja)
        db.session.commit()
        if byla_pobrana:
            flash("Usunięto pobraną część ze zlecenia — wyzwalacz SQL zwrócił ją na magazyn filii.", "success")
        else:
            flash("Usunięto pozycję części ze zlecenia.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd usuwania części (PostgreSQL): {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("zlecenia.szczegoly", zlecenie_id=zlecenie_id))
