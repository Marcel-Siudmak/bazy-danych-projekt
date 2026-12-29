from collections import defaultdict
from datetime import datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.auth_utils import wyciagnij_blad_db
from app.extensions import db
from app.models.klienci import Pojazd
from app.models.warsztat import Zlecenie, ZleceniePozycjaUslugi, ZlecenieUzytaCzesc

main_bp = Blueprint("main", __name__)


def _parse_date(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        return datetime.strptime(val, "%Y-%m-%d")
    except ValueError:
        return None


@main_bp.route("/")
@login_required
def index():
    # =====================================================================
    # 1. WIDOK KLIENTA: aktualne naprawy na górze + historia serwisowa per pojazd
    # =====================================================================
    if current_user.czy_klient:
        klient_id = current_user.klient_id
        wszystkie_zlecenia = db.session.execute(
            text(
                """
                SELECT v.*
                  FROM v_podsumowanie_zlecen v
                 WHERE fn_klient_moze_widziec_zlecenie(:klient_id, v.zlecenie_id)
                 ORDER BY v.data_przyjecia DESC, v.zlecenie_id DESC
                """
            ),
            {"klient_id": klient_id},
        ).mappings().all()

        widoczne_ids = [z["zlecenie_id"] for z in wszystkie_zlecenia]
        uslugi_per_zlecenie: dict[int, list] = defaultdict(list)
        if widoczne_ids:
            uslugi_rows = db.session.execute(
                text(
                    """
                    SELECT zpu.zlecenie_id, uk.nazwa, zpu.wykonana, zpu.zatwierdzona
                      FROM zlecenia_pozycje_uslug zpu
                      JOIN uslugi_katalog uk ON uk.id = zpu.usluga_id
                     WHERE zpu.zlecenie_id = ANY(:ids)
                     ORDER BY zpu.id
                    """
                ),
                {"ids": widoczne_ids},
            ).mappings().all()
            for row in uslugi_rows:
                uslugi_per_zlecenie[row["zlecenie_id"]].append(row)

        priorytet_klienta = {
            "do_akceptacji": 1,
            "gotowe": 2,
            "w_trakcie": 3,
            "oczekuje_na_czesci": 4,
            "przyjete": 5,
        }
        aktualne_naprawy = sorted(
            [z for z in wszystkie_zlecenia if z["status"] in priorytet_klienta],
            key=lambda z: (priorytet_klienta[z["status"]], -(z["zlecenie_id"])),
        )

        zlecenia_hist_per_pojazd: dict[int, list] = defaultdict(list)
        wszystkie_per_pojazd: dict[int, list] = defaultdict(list)
        for z in wszystkie_zlecenia:
            wszystkie_per_pojazd[z["pojazd_id"]].append(z)
            if z["status"] in ("wydane", "anulowane"):
                zlecenia_hist_per_pojazd[z["pojazd_id"]].append(z)

        pojazd_ids = sorted({z["pojazd_id"] for z in wszystkie_zlecenia})
        pojazdy = (
            db.session.execute(
                db.select(Pojazd).filter(Pojazd.id.in_(pojazd_ids)).order_by(Pojazd.id)
            ).scalars().all()
            if pojazd_ids
            else []
        )

        historia_pojazdow = []
        for p in pojazdy:
            wszystkie_p = wszystkie_per_pojazd.get(p.id, [])
            hist_p = zlecenia_hist_per_pojazd.get(p.id, [])
            wlasne_nieanulowane = [
                z for z in wszystkie_p if z["klient_id"] == klient_id and z["status"] != "anulowane"
            ]
            graniczne_zlecenie = wlasne_nieanulowane[0] if wlasne_nieanulowane else None
            ostatni_przebieg = (
                max(z["przebieg_przy_przyjeciu"] for z in wszystkie_p)
                if wszystkie_p
                else None
            )
            historia_pojazdow.append(
                {
                    "pojazd": p,
                    "zlecenia_historyczne": hist_p,
                    "graniczne_zlecenie": graniczne_zlecenie,
                    "ostatni_przebieg": ostatni_przebieg,
                    "liczba_wizyt": len(hist_p),
                }
            )

        return render_template(
            "klient_panel.html",
            aktualne_naprawy=aktualne_naprawy,
            historia_pojazdow=historia_pojazdow,
            uslugi_per_zlecenie=uslugi_per_zlecenie,
        )

    # =====================================================================
    # 2. WIDOK MECHANIKA: kolejka zadań FIFO (oczekuje_na_czesci spada na dół)
    # =====================================================================
    if current_user.czy_mechanik:
        serwis_id = current_user.aktywny_serwis_id
        prac_id = current_user.pracownik_id
        zakres = request.args.get("zakres", "moje").strip()
        if zakres not in ("moje", "filia"):
            zakres = "moje"

        filtr_moje_sql = ""
        params = {"sid": serwis_id}
        if zakres == "moje":
            params["prac_id"] = prac_id
            filtr_moje_sql = """
                AND (
                    EXISTS (
                        SELECT 1
                          FROM zlecenia_pozycje_uslug zpu
                         WHERE zpu.zlecenie_id = v.zlecenie_id
                           AND zpu.mechanik_id = :prac_id
                    )
                    OR (
                        v.status = 'przyjete'
                        AND NOT EXISTS (
                            SELECT 1
                              FROM zlecenia_pozycje_uslug zpu2
                             WHERE zpu2.zlecenie_id = v.zlecenie_id
                        )
                    )
                )
            """

        zlecenia_mech = db.session.execute(
            text(
                f"""
                SELECT *
                  FROM v_podsumowanie_zlecen v
                 WHERE v.serwis_id = :sid
                   AND v.status IN ('w_trakcie', 'przyjete', 'do_akceptacji', 'oczekuje_na_czesci')
                   {filtr_moje_sql}
                 ORDER BY
                     CASE v.status
                         WHEN 'w_trakcie'          THEN 1
                         WHEN 'przyjete'           THEN 2
                         WHEN 'do_akceptacji'      THEN 3
                         WHEN 'oczekuje_na_czesci' THEN 4
                         ELSE 5
                     END ASC,
                     v.data_przyjecia ASC,
                     v.zlecenie_id ASC
                """
            ),
            params,
        ).mappings().all()

        zadania_do_wykonania = [
            z for z in zlecenia_mech if z["status"] in ("w_trakcie", "przyjete")
        ]
        zadania_wstrzymane = [
            z for z in zlecenia_mech if z["status"] in ("do_akceptacji", "oczekuje_na_czesci")
        ]

        zlecenia_ids = [z["zlecenie_id"] for z in zlecenia_mech]
        uslugi_do_zrobienia: dict[int, list] = defaultdict(list)
        czesci_oczekujace: dict[int, list] = defaultdict(list)
        if zlecenia_ids:
            u_rows = db.session.execute(
                text(
                    """
                    SELECT zpu.zlecenie_id, uk.nazwa, zpu.planowane_rbg, zpu.wykonana, zpu.zatwierdzona, zpu.mechanik_id
                      FROM zlecenia_pozycje_uslug zpu
                      JOIN uslugi_katalog uk ON uk.id = zpu.usluga_id
                     WHERE zpu.zlecenie_id = ANY(:ids)
                     ORDER BY zpu.id
                    """
                ),
                {"ids": zlecenia_ids},
            ).mappings().all()
            for r in u_rows:
                if not r["wykonana"]:
                    uslugi_do_zrobienia[r["zlecenie_id"]].append(r)

            c_rows = db.session.execute(
                text(
                    """
                    SELECT zuc.zlecenie_id, cz.nazwa, zuc.ilosc, cz.jednostka_miary, zuc.status,
                           zuc.przesuniecie_id, zuc.dostawa_id
                      FROM zlecenia_uzyte_czesci zuc
                      JOIN czesci cz ON cz.id = zuc.czesc_id
                     WHERE zuc.zlecenie_id = ANY(:ids)
                       AND zuc.status IN ('zamowiona_mm', 'zamowiona_dostawa')
                     ORDER BY zuc.id
                    """
                ),
                {"ids": zlecenia_ids},
            ).mappings().all()
            for r in c_rows:
                czesci_oczekujace[r["zlecenie_id"]].append(r)

        nazwa_filii = current_user.pracownik.serwis.nazwa if current_user.pracownik else ""
        return render_template(
            "mechanik_panel.html",
            nazwa_filii=nazwa_filii,
            zakres=zakres,
            zadania_do_wykonania=zadania_do_wykonania,
            zadania_wstrzymane=zadania_wstrzymane,
            uslugi_do_zrobienia=uslugi_do_zrobienia,
            czesci_oczekujace=czesci_oczekujace,
        )

    # =====================================================================
    # 3. MAGAZYNIER / LOGISTYK -> główny panel magazynu i kontroli procesu
    # =====================================================================
    if current_user.czy_magazynier:
        return redirect(url_for("magazyn.stany"))

    # =====================================================================
    # 4. DORADCA: startuje od listy zleceń swojej filii
    # =====================================================================
    if not current_user.moze_przegladac_dashboard:
        return redirect(url_for("zlecenia.index"))

    # =====================================================================
    # 4. KIEROWNIK (swoja filia) i ADMIN (cała sieć): Dashboard raportowy
    # =====================================================================
    data_od_str = request.args.get("data_od", "").strip()
    data_do_str = request.args.get("data_do", "").strip()
    data_od = _parse_date(data_od_str)
    data_do_raw = _parse_date(data_do_str)
    data_do = (data_do_raw + timedelta(days=1) - timedelta(seconds=1)) if data_do_raw else None

    raport_all = db.session.execute(
        text("SELECT * FROM fn_raport_przychodow_serwisu(:data_od, :data_do)"),
        {"data_od": data_od, "data_do": data_do},
    ).mappings().all()

    if current_user.czy_admin:
        raport = raport_all
        nazwa_filii = None
        alerty = db.session.execute(
            text("SELECT * FROM v_alerty_magazynowe")
        ).mappings().all()
        aktywne_zlecenia = db.session.execute(
            text(
                """
                SELECT *
                  FROM v_podsumowanie_zlecen
                 WHERE status IN ('przyjete', 'do_akceptacji', 'w_trakcie', 'oczekuje_na_czesci', 'gotowe')
                 ORDER BY data_przyjecia DESC, zlecenie_id DESC
                 LIMIT 10
                """
            )
        ).mappings().all()
    else:
        serwis_id = current_user.aktywny_serwis_id
        raport = [r for r in raport_all if r["serwis_id"] == serwis_id]
        nazwa_filii = current_user.pracownik.serwis.nazwa if current_user.pracownik else None
        alerty = db.session.execute(
            text("SELECT * FROM v_alerty_magazynowe WHERE serwis_id = :sid"),
            {"sid": serwis_id},
        ).mappings().all()
        aktywne_zlecenia = db.session.execute(
            text(
                """
                SELECT *
                  FROM v_podsumowanie_zlecen
                 WHERE serwis_id = :sid
                   AND status IN ('przyjete', 'do_akceptacji', 'w_trakcie', 'oczekuje_na_czesci', 'gotowe')
                 ORDER BY data_przyjecia DESC, zlecenie_id DESC
                 LIMIT 10
                """
            ),
            {"sid": serwis_id},
        ).mappings().all()

    suma_przychod = sum(r["przychod_calkowity"] for r in raport)
    suma_aktywne = sum(r["liczba_zlecen_aktywnych"] for r in raport)
    suma_zakonczone = sum(r["liczba_zlecen_zakonczonych"] for r in raport)

    return render_template(
        "index.html",
        raport=raport,
        nazwa_filii=nazwa_filii,
        alerty=alerty,
        aktywne_zlecenia=aktywne_zlecenia,
        data_od=data_od_str,
        data_do=data_do_str,
        suma_przychod=suma_przychod,
        suma_aktywne=suma_aktywne,
        suma_zakonczone=suma_zakonczone,
    )


@main_bp.route("/moje-zlecenie/<int:zlecenie_id>")
@login_required
def moje_zlecenie(zlecenie_id: int):
    if not current_user.czy_klient:
        abort(403)

    zlecenie = db.session.execute(
        db.select(Zlecenie)
        .options(
            joinedload(Zlecenie.pozycje_uslug).joinedload(ZleceniePozycjaUslugi.usluga),
            joinedload(Zlecenie.pozycje_uslug).joinedload(ZleceniePozycjaUslugi.mechanik),
            joinedload(Zlecenie.uzyte_czesci).joinedload(ZlecenieUzytaCzesc.czesc),
        )
        .filter_by(id=zlecenie_id)
    ).unique().scalars().first()

    if zlecenie is None:
        abort(404)

    moze_widziec = db.session.execute(
        text("SELECT fn_klient_moze_widziec_zlecenie(:kid, :zid)"),
        {"kid": current_user.klient_id, "zid": zlecenie_id},
    ).scalar()
    if not moze_widziec:
        abort(403)

    czy_zleceniodawca = zlecenie.klient_id == current_user.klient_id

    podsumowanie = db.session.execute(
        text("SELECT * FROM v_podsumowanie_zlecen WHERE zlecenie_id = :zid"),
        {"zid": zlecenie_id},
    ).mappings().first()

    return render_template(
        "klient_zlecenie.html",
        zlecenie=zlecenie,
        podsumowanie=podsumowanie,
        czy_zleceniodawca=czy_zleceniodawca,
    )


@main_bp.route("/moje-zlecenie/<int:zlecenie_id>/zatwierdz", methods=["POST"])
@login_required
def klient_zatwierdz_kosztorys(zlecenie_id: int):
    if not current_user.czy_klient:
        abort(403)

    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if zlecenie.klient_id != current_user.klient_id:
        abort(403)

    byl_aneks = bool(zlecenie.kosztorys_zatwierdzony)
    try:
        db.session.execute(
            text("CALL sp_zatwierdz_kosztorys(:zid)"),
            {"zid": zlecenie_id},
        )
        db.session.commit()
        db.session.refresh(zlecenie)
        if zlecenie.status == "oczekuje_na_czesci":
            flash(
                "Zatwierdzono! Ponieważ części brakowało w lokalnym magazynie, "
                "zostały one automatycznie zamówione.",
                "warning",
            )
        elif byl_aneks:
            flash("Zatwierdziłeś dodatkowe propozycje — serwis kontynuuje naprawę z rozszerzonym zakresem.", "success")
        else:
            flash("Zatwierdziłeś kosztorys — serwis może przystąpić do realizacji naprawy.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Nie udało się zatwierdzić kosztorysu: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("main.moje_zlecenie", zlecenie_id=zlecenie_id))


@main_bp.route("/moje-zlecenie/<int:zlecenie_id>/odrzuc-propozycje", methods=["POST"])
@login_required
def klient_odrzuc_propozycje(zlecenie_id: int):
    if not current_user.czy_klient:
        abort(403)

    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if zlecenie.klient_id != current_user.klient_id:
        abort(403)

    try:
        db.session.execute(
            text("CALL sp_odrzuc_propozycje(:zid)"),
            {"zid": zlecenie_id},
        )
        db.session.commit()
        flash(
            "Odrzucono dodatkowe propozycje — dotychczas zatwierdzona naprawa jest kontynuowana bez zmian.",
            "info",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Nie udało się odrzucić propozycji: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("main.moje_zlecenie", zlecenie_id=zlecenie_id))


@main_bp.route("/moje-zlecenie/<int:zlecenie_id>/anuluj", methods=["POST"])
@login_required
def klient_anuluj_zlecenie(zlecenie_id: int):
    if not current_user.czy_klient:
        abort(403)

    zlecenie = db.session.get(Zlecenie, zlecenie_id)
    if zlecenie is None:
        abort(404)
    if zlecenie.klient_id != current_user.klient_id:
        abort(403)

    if zlecenie.status not in ("przyjete", "do_akceptacji"):
        flash("Nie można samodzielnie wycofać zlecenia po rozpoczęciu naprawy — skontaktuj się z doradcą serwisowym.", "error")
        return redirect(url_for("main.moje_zlecenie", zlecenie_id=zlecenie_id))

    try:
        db.session.execute(
            text("CALL sp_anuluj_zlecenie(:zid)"),
            {"zid": zlecenie_id},
        )
        db.session.commit()
        flash(f"Zlecenie #{zlecenie_id} zostało wycofane (anulowane).", "info")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Nie udało się anulować zlecenia: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("main.moje_zlecenie", zlecenie_id=zlecenie_id))
