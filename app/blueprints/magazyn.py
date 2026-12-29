from collections import defaultdict
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import and_, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.auth_utils import wyciagnij_blad_db, wymaga_uprawnienia
from app.extensions import db
from app.models.logistyka import (
    Dostawa,
    DostawaPozycja,
    Dostawca,
    PrzesuniecieMagazynowe,
    PrzesuniecieMagazynowePozycja,
)
from app.models.magazyn import (
    Czesc,
    CzescDostawca,
    CzescKompatybilnosc,
    KategoriaCzesci,
    MagazynStan,
)
from app.models.organizacja import Serwis
from app.models.warsztat import UslugaKatalog

magazyn_bp = Blueprint("magazyn", __name__)


def _bezpieczny_next(fallback_url: str) -> str:
    cel = request.form.get("next", "").strip()
    if cel.endswith("?"):
        cel = cel[:-1]
    if cel.startswith("/") and not cel.startswith("//"):
        return cel
    return fallback_url


def _redirect_stany(serwis: str | int | None = None):
    if current_user.czy_admin and serwis is not None and str(serwis).strip():
        return redirect(url_for("magazyn.stany", serwis=str(serwis).strip()))
    return redirect(url_for("magazyn.stany"))


@magazyn_bp.route("/")
@wymaga_uprawnienia("moze_zarzadzac_katalogiem")
def index():
    czesci = db.session.execute(
        db.select(Czesc)
        .options(
            joinedload(Czesc.kategoria),
            joinedload(Czesc.kompatybilne_pojazdy),
            joinedload(Czesc.dostawcy_czesci).joinedload(CzescDostawca.dostawca),
        )
        .order_by(Czesc.id)
    ).unique().scalars().all()
    kategorie = db.session.execute(
        db.select(KategoriaCzesci).order_by(KategoriaCzesci.nazwa)
    ).scalars().all()
    uslugi = db.session.execute(
        db.select(UslugaKatalog).order_by(UslugaKatalog.id)
    ).scalars().all()
    return render_template(
        "magazyn/czesci_lista.html",
        czesci=czesci,
        kategorie=kategorie,
        uslugi=uslugi,
    )


@magazyn_bp.route("/czesci/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def dodaj_czesc():
    fallback = url_for("magazyn.stany") if not current_user.moze_zarzadzac_katalogiem else url_for("magazyn.index")
    cel_powrotu = _bezpieczny_next(fallback)

    try:
        kategoria_id = int(request.form.get("kategoria_id", ""))
        cena = Decimal(request.form.get("cena_sprzedazy_brutto", "").strip())
    except (ValueError, InvalidOperation):
        flash("Nieprawidłowa kategoria lub cena sprzedaży.", "error")
        return redirect(cel_powrotu)

    kod_producenta = request.form.get("kod_producenta", "").strip()
    kod_oem = request.form.get("kod_oem", "").strip() or None
    nazwa = request.form.get("nazwa", "").strip()
    jednostka_miary = request.form.get("jednostka_miary", "szt").strip() or "szt"

    if not kod_producenta or not nazwa or cena < 0:
        flash("Kod producenta, nazwa i nieujemna cena są wymagane.", "error")
        return redirect(cel_powrotu)

    stan_min_raw = request.form.get("stan_minimalny", "").strip()
    try:
        stan_minimalny = Decimal(stan_min_raw) if stan_min_raw else Decimal("0")
    except InvalidOperation:
        flash("Nieprawidłowa wartość stanu minimalnego.", "error")
        return redirect(cel_powrotu)

    if stan_minimalny < 0:
        flash("Stan minimalny nie może być ujemny.", "error")
        return redirect(cel_powrotu)

    if current_user.czy_admin:
        serwis_raw = request.form.get("serwis_id", "").strip()
        if serwis_raw:
            try:
                target_serwis_id = int(serwis_raw)
            except ValueError:
                flash("Nieprawidłowa placówka docelowa.", "error")
                return redirect(cel_powrotu)
        else:
            pierwszy = db.session.execute(db.select(Serwis.id).order_by(Serwis.id).limit(1)).scalar()
            target_serwis_id = pierwszy
    else:
        target_serwis_id = current_user.aktywny_serwis_id

    # Parsowanie dostawców (opcjonalne, wiele wierszy)
    dostawca_ids = request.form.getlist("dostawca_id[]")
    ceny_zakupu = request.form.getlist("cena_zakupu_netto[]")
    czasy_dostawy = request.form.getlist("czas_dostawy_dni[]")
    dostawcy_dane: dict[int, tuple[Decimal, int]] = {}
    for idx, d_raw in enumerate(dostawca_ids):
        d_raw = d_raw.strip()
        c_raw = ceny_zakupu[idx].strip() if idx < len(ceny_zakupu) else ""
        t_raw = czasy_dostawy[idx].strip() if idx < len(czasy_dostawy) else ""
        if not d_raw or not c_raw:
            continue
        try:
            did = int(d_raw)
            c_netto = Decimal(c_raw)
            dni = int(t_raw) if t_raw else 2
        except (ValueError, InvalidOperation):
            flash("Nieprawidłowe dane oferty dostawcy (cena netto / czas dostawy).", "error")
            return redirect(cel_powrotu)
        if c_netto < 0 or dni < 0:
            flash("Cena zakupu i czas dostawy nie mogą być ujemne.", "error")
            return redirect(cel_powrotu)
        dostawcy_dane[did] = (c_netto, dni)

    # Parsowanie kompatybilnych pojazdów (opcjonalne, wiele wierszy)
    marki = request.form.getlist("komp_marka[]")
    modele = request.form.getlist("komp_model[]")
    kody_sil = request.form.getlist("komp_kod_silnika[]")
    pojemnosci = request.form.getlist("komp_pojemnosc_cm3[]")
    lata_od = request.form.getlist("komp_rok_od[]")
    lata_do = request.form.getlist("komp_rok_do[]")
    komp_dane: list[dict] = []
    n_komp = max(len(marki), len(modele), 0)
    for idx in range(n_komp):
        marka = marki[idx].strip() if idx < len(marki) else ""
        model = modele[idx].strip() if idx < len(modele) else ""
        if not marka and not model:
            continue
        if not marka or not model:
            flash("Dla każdego kompatybilnego pojazdu podaj zarówno markę, jak i model.", "error")
            return redirect(cel_powrotu)
        kod_sil = (kody_sil[idx].strip().upper() or None) if idx < len(kody_sil) else None
        poj_raw = pojemnosci[idx].strip() if idx < len(pojemnosci) else ""
        r_od_raw = lata_od[idx].strip() if idx < len(lata_od) else ""
        r_do_raw = lata_do[idx].strip() if idx < len(lata_do) else ""
        try:
            poj = int(poj_raw) if poj_raw else None
            r_od = int(r_od_raw) if r_od_raw else None
            r_do = int(r_do_raw) if r_do_raw else None
        except ValueError:
            flash("Lata produkcji oraz pojemność kompatybilnego pojazdu muszą być liczbami całkowitymi.", "error")
            return redirect(cel_powrotu)
        komp_dane.append(
            {
                "marka": marka,
                "model": model,
                "kod_silnika": kod_sil,
                "pojemnosc_cm3": poj,
                "rok_od": r_od,
                "rok_do": r_do,
            }
        )

    try:
        # 1) Dodaj część (trigger trg_sync_nowa_czesc_magazyny zsynchronizuje wszystkie filie z min=0)
        nowa = Czesc(
            kategoria_id=kategoria_id,
            kod_producenta=kod_producenta,
            kod_oem=kod_oem,
            nazwa=nazwa,
            jednostka_miary=jednostka_miary,
            cena_sprzedazy_brutto=cena,
        )
        db.session.add(nowa)
        db.session.flush()

        # 2) Dodaj kompatybilne pojazdy oraz dostawców PRZED ustawieniem lokalnego minimum
        for k in komp_dane:
            db.session.add(CzescKompatybilnosc(czesc_id=nowa.id, **k))
        for did, (c_netto, dni) in dostawcy_dane.items():
            db.session.add(
                CzescDostawca(
                    czesc_id=nowa.id,
                    dostawca_id=did,
                    cena_zakupu_netto=c_netto,
                    czas_dostawy_dni=dni,
                )
            )
        db.session.flush()

        # 3) Ustaw lokalne minimum w magazynie (odpala trg_auto_uzupelnij_minimum tylko w tej filii)
        if stan_minimalny > 0 and target_serwis_id is not None:
            lokalny = db.session.get(MagazynStan, (target_serwis_id, nowa.id))
            if lokalny is None:
                db.session.add(
                    MagazynStan(
                        serwis_id=target_serwis_id,
                        czesc_id=nowa.id,
                        ilosc=Decimal("0"),
                        stan_minimalny=stan_minimalny,
                    )
                )
            else:
                lokalny.stan_minimalny = stan_minimalny

        db.session.commit()
        kom = (
            f"Dodano część „{nowa.nazwa}” i zsynchronizowano ją ze wszystkimi magazynami sieci "
            f"(dostawcy: {len(dostawcy_dane)}, kompatybilne pojazdy: {len(komp_dane)}; "
            "w pozostałych filiach domyślne minimum to 0)."
        )
        if stan_minimalny > 0:
            kom += f" Dla Twojego magazynu ustawiono minimum {stan_minimalny} — brakującą ilość zamówiono automatycznie."
        flash(kom, "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd dodawania części: {wyciagnij_blad_db(exc)}", "error")

    return redirect(cel_powrotu)


@magazyn_bp.route("/czesci/<int:czesc_id>/edytuj", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def edytuj_czesc(czesc_id: int):
    cel_powrotu = _bezpieczny_next(url_for("magazyn.stany"))
    czesc = db.session.get(Czesc, czesc_id)
    if czesc is None:
        abort(404)

    try:
        kategoria_id = int(request.form.get("kategoria_id", ""))
        cena = Decimal(request.form.get("cena_sprzedazy_brutto", "").strip())
    except (ValueError, InvalidOperation):
        flash("Nieprawidłowa kategoria lub cena sprzedaży.", "error")
        return redirect(cel_powrotu)

    kod_producenta = request.form.get("kod_producenta", "").strip()
    kod_oem = request.form.get("kod_oem", "").strip() or None
    nazwa = request.form.get("nazwa", "").strip()
    jednostka_miary = request.form.get("jednostka_miary", "szt").strip() or "szt"

    if not kod_producenta or not nazwa or cena < 0:
        flash("Kod producenta, nazwa i nieujemna cena są wymagane.", "error")
        return redirect(cel_powrotu)

    try:
        czesc.kategoria_id = kategoria_id
        czesc.kod_producenta = kod_producenta
        czesc.kod_oem = kod_oem
        czesc.nazwa = nazwa
        czesc.jednostka_miary = jednostka_miary
        czesc.cena_sprzedazy_brutto = cena
        db.session.commit()
        flash(
            f"Zaktualizowano część „{czesc.nazwa}” — zmiany są zsynchronizowane we wszystkich magazynach sieci "
            "(lokalne minima pozostały bez zmian).",
            "success",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd edycji części: {wyciagnij_blad_db(exc)}", "error")

    return redirect(cel_powrotu)


@magazyn_bp.route("/uslugi/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_zarzadzac_katalogiem")
def dodaj_usluge():
    nazwa = request.form.get("nazwa", "").strip()
    try:
        cena = Decimal(request.form.get("cena_bazowa_robocizny", "").strip())
        czas_raw = request.form.get("domyslny_czas_rbg", "").strip()
        czas = Decimal(czas_raw) if czas_raw else None
    except InvalidOperation:
        flash("Nieprawidłowy format ceny lub czasu RBG.", "error")
        return redirect(url_for("magazyn.index"))

    if not nazwa or cena < 0:
        flash("Nazwa usługi i nieujemna cena są wymagane.", "error")
        return redirect(url_for("magazyn.index"))

    try:
        nowa = UslugaKatalog(
            nazwa=nazwa,
            cena_bazowa_robocizny=cena,
            domyslny_czas_rbg=czas,
        )
        db.session.add(nowa)
        db.session.commit()
        flash(f"Dodano usługę „{nowa.nazwa}” do katalogu.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd dodawania usługi: {wyciagnij_blad_db(exc)}", "error")

    return redirect(url_for("magazyn.index"))


def _filtr_po_pojezdzie_subquery(pojazd_q: str):
    tokeny = [t.strip() for t in pojazd_q.split() if t.strip()]
    sub = db.select(CzescKompatybilnosc.czesc_id)
    for t in tokeny:
        pat = f"%{t}%"
        warunki = [
            CzescKompatybilnosc.marka.ilike(pat),
            CzescKompatybilnosc.model.ilike(pat),
            CzescKompatybilnosc.kod_silnika.ilike(pat),
        ]
        if t.isdigit():
            val = int(t)
            warunki.append(CzescKompatybilnosc.pojemnosc_cm3 == val)
            warunki.append(
                and_(
                    or_(CzescKompatybilnosc.rok_od.is_(None), CzescKompatybilnosc.rok_od <= val),
                    or_(CzescKompatybilnosc.rok_do.is_(None), CzescKompatybilnosc.rok_do >= val),
                )
            )
        sub = sub.filter(or_(*warunki))
    return sub


@magazyn_bp.route("/stany")
@wymaga_uprawnienia("moze_przegladac_stany")
def stany():
    q = request.args.get("q", "").strip()
    pojazd_q = request.args.get("pojazd", "").strip()
    serwis_param = request.args.get("serwis", "").strip()
    tylko_braki = request.args.get("tylko_braki") == "1"

    if current_user.czy_admin:
        if not serwis_param:
            serwis_param = "all"
        serwisy = db.session.execute(db.select(Serwis).order_by(Serwis.id)).scalars().all()
        wybrany_serwis_id = None
        if serwis_param != "all":
            try:
                wybrany_serwis_id = int(serwis_param)
            except ValueError:
                serwis_param = "all"
    else:
        own_sid = current_user.aktywny_serwis_id
        if own_sid is None:
            abort(403)
        if serwis_param and serwis_param != str(own_sid):
            abort(403)
        wybrany_serwis_id = own_sid
        serwis_param = str(own_sid)
        serwisy = []

    dostawcy = db.session.execute(db.select(Dostawca).order_by(Dostawca.nazwa)).scalars().all()
    kategorie = db.session.execute(
        db.select(KategoriaCzesci).order_by(KategoriaCzesci.nazwa)
    ).scalars().all()

    if wybrany_serwis_id is not None:
        # Widok konkretnej filii: pokazuje WSZYSTKIE części (również ze stanem 0) z pełną kontrolą
        stmt = (
            db.select(Czesc, MagazynStan)
            .join(KategoriaCzesci, KategoriaCzesci.id == Czesc.kategoria_id)
            .outerjoin(
                MagazynStan,
                and_(
                    MagazynStan.czesc_id == Czesc.id,
                    MagazynStan.serwis_id == wybrany_serwis_id,
                ),
            )
            .options(
                joinedload(Czesc.kategoria),
                joinedload(Czesc.kompatybilne_pojazdy),
                joinedload(Czesc.dostawcy_czesci).joinedload(CzescDostawca.dostawca),
            )
            .order_by(Czesc.nazwa)
        )
        if q:
            pattern = f"%{q}%"
            stmt = stmt.filter(
                or_(
                    Czesc.nazwa.ilike(pattern),
                    Czesc.kod_producenta.ilike(pattern),
                    Czesc.kod_oem.ilike(pattern),
                    KategoriaCzesci.nazwa.ilike(pattern),
                )
            )
        if pojazd_q:
            stmt = stmt.filter(Czesc.id.in_(_filtr_po_pojezdzie_subquery(pojazd_q)))
        if tylko_braki:
            stmt = stmt.filter(MagazynStan.ilosc < MagazynStan.stan_minimalny)
        wyniki_filii = db.session.execute(stmt).unique().all()
        wybrany_serwis = db.session.get(Serwis, wybrany_serwis_id)

        dostawy_w_drodze = defaultdict(list)
        otwarte_dostawy_poz = db.session.execute(
            db.select(DostawaPozycja)
            .join(Dostawa, Dostawa.id == DostawaPozycja.dostawa_id)
            .options(joinedload(DostawaPozycja.dostawa).joinedload(Dostawa.dostawca))
            .filter(
                Dostawa.serwis_id == wybrany_serwis_id,
                Dostawa.status.in_(("zamowione", "w_transporcie", "przyjete_czesciowo")),
                DostawaPozycja.ilosc_zamowiona > DostawaPozycja.ilosc_przyjeta,
            )
            .order_by(Dostawa.id)
        ).unique().scalars().all()
        for dp in otwarte_dostawy_poz:
            dostawy_w_drodze[dp.czesc_id].append(
                {
                    "dostawa": dp.dostawa,
                    "ilosc_pozostala": dp.ilosc_zamowiona - dp.ilosc_przyjeta,
                }
            )

        mm_w_drodze = defaultdict(list)
        otwarte_mm_poz = db.session.execute(
            db.select(PrzesuniecieMagazynowePozycja)
            .join(
                PrzesuniecieMagazynowe,
                PrzesuniecieMagazynowe.id == PrzesuniecieMagazynowePozycja.przesuniecie_id,
            )
            .options(
                joinedload(PrzesuniecieMagazynowePozycja.przesuniecie).joinedload(
                    PrzesuniecieMagazynowe.serwis_zrodlowy
                )
            )
            .filter(
                PrzesuniecieMagazynowe.serwis_docelowy_id == wybrany_serwis_id,
                PrzesuniecieMagazynowe.status == "w_drodze",
            )
            .order_by(PrzesuniecieMagazynowe.id)
        ).unique().scalars().all()
        for pmp in otwarte_mm_poz:
            mm_w_drodze[pmp.czesc_id].append(
                {
                    "przesuniecie": pmp.przesuniecie,
                    "ilosc": pmp.ilosc,
                }
            )

        return render_template(
            "magazyn/stany_magazynowe.html",
            tryb_filii=True,
            wybrany_serwis=wybrany_serwis,
            wyniki_filii=wyniki_filii,
            dostawy_w_drodze=dostawy_w_drodze,
            mm_w_drodze=mm_w_drodze,
            stany=[],
            serwisy=serwisy,
            dostawcy=dostawcy,
            kategorie=kategorie,
            serwis_param=serwis_param,
            tylko_braki=tylko_braki,
            q=q,
            pojazd_q=pojazd_q,
        )

    # Widok całej sieci (serwis=all)
    stmt = (
        db.select(MagazynStan)
        .join(Czesc, Czesc.id == MagazynStan.czesc_id)
        .join(KategoriaCzesci, KategoriaCzesci.id == Czesc.kategoria_id)
        .options(
            joinedload(MagazynStan.serwis),
            joinedload(MagazynStan.czesc).joinedload(Czesc.kategoria),
            joinedload(MagazynStan.czesc).joinedload(Czesc.kompatybilne_pojazdy),
            joinedload(MagazynStan.czesc)
            .joinedload(Czesc.dostawcy_czesci)
            .joinedload(CzescDostawca.dostawca),
        )
        .order_by(MagazynStan.serwis_id, MagazynStan.czesc_id)
    )
    if q:
        pattern = f"%{q}%"
        stmt = stmt.filter(
            or_(
                Czesc.nazwa.ilike(pattern),
                Czesc.kod_producenta.ilike(pattern),
                Czesc.kod_oem.ilike(pattern),
                KategoriaCzesci.nazwa.ilike(pattern),
            )
        )
    if pojazd_q:
        stmt = stmt.filter(Czesc.id.in_(_filtr_po_pojezdzie_subquery(pojazd_q)))
    if tylko_braki:
        stmt = stmt.filter(MagazynStan.ilosc < MagazynStan.stan_minimalny)

    lista_stanow = db.session.execute(stmt).unique().scalars().all()
    return render_template(
        "magazyn/stany_magazynowe.html",
        tryb_filii=False,
        wybrany_serwis=None,
        wyniki_filii=[],
        dostawy_w_drodze={},
        mm_w_drodze={},
        stany=lista_stanow,
        serwisy=serwisy,
        dostawcy=dostawcy,
        kategorie=kategorie,
        serwis_param=serwis_param,
        tylko_braki=tylko_braki,
        q=q,
        pojazd_q=pojazd_q,
    )


@magazyn_bp.route("/stany/minimum", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def aktualizuj_minimum():
    try:
        serwis_id = int(request.form.get("serwis_id", ""))
        czesc_id = int(request.form.get("czesc_id", ""))
        stan_minimalny = Decimal(request.form.get("stan_minimalny", "").strip())
    except (ValueError, InvalidOperation):
        flash("Nieprawidłowe dane stanu minimalnego.", "error")
        return redirect(url_for("magazyn.stany"))

    if not current_user.czy_admin and current_user.aktywny_serwis_id != serwis_id:
        abort(403)

    if stan_minimalny < 0:
        flash("Stan minimalny nie może być ujemny.", "error")
        return _redirect_stany(serwis_id)

    try:
        rekord = db.session.get(MagazynStan, (serwis_id, czesc_id))
        if rekord is None:
            rekord = MagazynStan(
                serwis_id=serwis_id,
                czesc_id=czesc_id,
                ilosc=Decimal("0"),
                stan_minimalny=stan_minimalny,
            )
            db.session.add(rekord)
        else:
            rekord.stan_minimalny = stan_minimalny
        db.session.commit()
        if rekord.ilosc < rekord.stan_minimalny:
            flash(
                "Zaktualizowano minimalny stan magazynowy. "
                "Ponieważ stan jest poniżej minimum, brakująca ilość została automatycznie zamówiona — "
                "możesz zatwierdzić odbiór bezpośrednio przy pozycji.",
                "success",
            )
        else:
            flash("Zaktualizowano minimalny stan magazynowy.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd aktualizacji: {wyciagnij_blad_db(exc)}", "error")

    return _redirect_stany(serwis_id)


@magazyn_bp.route("/czesci/<int:czesc_id>/kompatybilnosc/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def dodaj_kompatybilnosc(czesc_id: int):
    czesc = db.session.get(Czesc, czesc_id)
    if czesc is None:
        abort(404)

    marka = request.form.get("marka", "").strip()
    model = request.form.get("model", "").strip()
    kod_silnika = request.form.get("kod_silnika", "").strip().upper() or None
    rok_od_raw = request.form.get("rok_od", "").strip()
    rok_do_raw = request.form.get("rok_do", "").strip()
    poj_raw = request.form.get("pojemnosc_cm3", "").strip()
    back_serwis = request.form.get("serwis", "").strip() or None

    if not marka or not model:
        flash("Marka i model pojazdu są wymagane.", "error")
        return _redirect_stany(back_serwis)

    try:
        rok_od = int(rok_od_raw) if rok_od_raw else None
        rok_do = int(rok_do_raw) if rok_do_raw else None
        pojemnosc_cm3 = int(poj_raw) if poj_raw else None
    except ValueError:
        flash("Lata produkcji oraz pojemność muszą być liczbami całkowitymi.", "error")
        return _redirect_stany(back_serwis)

    try:
        db.session.add(
            CzescKompatybilnosc(
                czesc_id=czesc.id,
                marka=marka,
                model=model,
                rok_od=rok_od,
                rok_do=rok_do,
                kod_silnika=kod_silnika,
                pojemnosc_cm3=pojemnosc_cm3,
            )
        )
        db.session.commit()
        flash(f"Dodano kompatybilny pojazd {marka} {model} do części „{czesc.nazwa}”.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd zapisu kompatybilności: {wyciagnij_blad_db(exc)}", "error")

    return _redirect_stany(back_serwis)


@magazyn_bp.route("/kompatybilnosc/<int:komp_id>/usun", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def usun_kompatybilnosc(komp_id: int):
    komp = db.session.get(CzescKompatybilnosc, komp_id)
    if komp is None:
        abort(404)
    back_serwis = request.form.get("serwis", "").strip() or None
    try:
        db.session.delete(komp)
        db.session.commit()
        flash("Usunięto wpis kompatybilności pojazdu.", "info")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd usuwania kompatybilności: {wyciagnij_blad_db(exc)}", "error")

    return _redirect_stany(back_serwis)


@magazyn_bp.route("/czesci/<int:czesc_id>/dostawcy/dodaj", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def dodaj_dostawce_czesci(czesc_id: int):
    czesc = db.session.get(Czesc, czesc_id)
    if czesc is None:
        abort(404)

    back_serwis = request.form.get("serwis", "").strip() or None
    try:
        dostawca_id = int(request.form.get("dostawca_id", ""))
        cena_netto = Decimal(request.form.get("cena_zakupu_netto", "").strip())
        czas_dni = int(request.form.get("czas_dostawy_dni", "2").strip())
    except (ValueError, InvalidOperation):
        flash("Nieprawidłowe dane dostawcy części.", "error")
        return _redirect_stany(back_serwis)

    try:
        istniejacy = db.session.get(CzescDostawca, (czesc_id, dostawca_id))
        if istniejacy is None:
            db.session.add(
                CzescDostawca(
                    czesc_id=czesc_id,
                    dostawca_id=dostawca_id,
                    cena_zakupu_netto=cena_netto,
                    czas_dostawy_dni=czas_dni,
                )
            )
            kom = "Przypisano dostawcę do części."
        else:
            istniejacy.cena_zakupu_netto = cena_netto
            istniejacy.czas_dostawy_dni = czas_dni
            kom = "Zaktualizowano ofertę dostawcy dla tej części."
        db.session.commit()
        flash(kom, "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd zapisu dostawcy części: {wyciagnij_blad_db(exc)}", "error")

    return _redirect_stany(back_serwis)


@magazyn_bp.route("/czesci/<int:czesc_id>/dostawcy/<int:dostawca_id>/usun", methods=["POST"])
@wymaga_uprawnienia("moze_obslugiwac_logistyke")
def usun_dostawce_czesci(czesc_id: int, dostawca_id: int):
    powiazanie = db.session.get(CzescDostawca, (czesc_id, dostawca_id))
    if powiazanie is None:
        abort(404)
    back_serwis = request.form.get("serwis", "").strip() or None
    try:
        db.session.delete(powiazanie)
        db.session.commit()
        flash("Usunięto powiązanie dostawcy z częścią.", "info")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Błąd usuwania dostawcy części: {wyciagnij_blad_db(exc)}", "error")

    return _redirect_stany(back_serwis)
