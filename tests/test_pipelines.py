from decimal import Decimal
import re

from tests.base import PipelineTestCase, reset_database


def tearDownModule() -> None:
    # Po zakończeniu wszystkich testów zostawiamy bazę w czystym stanie seedowym
    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    reset_database(app)


class TestBusinessPipelines(PipelineTestCase):
    def test_pipeline_1_pelny_cykl_b2b_duplikat_i_aneksy(self) -> None:
        """Pełny cykl B2B: firma bez imienia/nazwiska -> edycja tel -> blokady -> duplikat -> aneks odrzucony -> aneks zatwierdzony -> wydanie -> raport."""
        doradca = self.client_for("doradca")
        mechanik = self.client_for("mechanik")
        kierownik = self.client_for("kierownik")

        # 1) Doradca zakłada firmę B2B (bez imienia/nazwiska, BEZ loginu i hasła — tylko telefon)
        r_k = doradca.post(
            "/klienci/dodaj",
            data={
                "firma_nazwa": "Trans-Cargo Sp. z o.o.",
                "nip": "8991112233",
                "telefon": "71 500 60 70",
                "email": "biuro@transcargo.pl",
            },
            follow_redirects=True,
        )
        self.assertEqual(r_k.status_code, 200)
        self.assertIn("Trans-Cargo Sp. z o.o.", r_k.data.decode("utf-8"))
        klient_id = self.query_one("SELECT id FROM klienci WHERE nip = '8991112233'")[0]

        # 2) Doradca aktualizuje numer telefonu klienta
        r_tel = doradca.post(f"/klienci/{klient_id}/telefon", data={"telefon": "500 123 456"}, follow_redirects=True)
        self.assertEqual(r_tel.status_code, 200)
        self.assertEqual(self.query_one("SELECT telefon FROM klienci WHERE id = :id", {"id": klient_id})[0], "500 123 456")

        # 3) Doradca rejestruje auto (Audi A4 B6 ALT — bez pola Właściciel!) i otwiera zlecenie
        r_p = doradca.post(
            "/klienci/pojazdy/dodaj",
            data={
                "vin": "WAUZZZ8E99A000111",
                "nr_rejestracyjny": "DW 8899C",
                "marka": "Audi",
                "model": "A4 B6",
                "rok_produkcji": "2003",
                "kod_silnika": "ALT",
                "pojemnosc_cm3": "1984",
            },
            follow_redirects=True,
        )
        self.assertEqual(r_p.status_code, 200)
        pojazd_id = self.query_one("SELECT id FROM pojazdy WHERE vin = 'WAUZZZ8E99A000111'")[0]

        r_zl = doradca.post(
            "/zlecenia/nowe",
            data={
                "pojazd_id": str(pojazd_id),
                "klient_id": str(klient_id),
                "przebieg_przy_przyjeciu": "198500",
                "opis_usterki": "Przegląd okresowy + diagnostyka",
            },
            follow_redirects=False,
        )
        self.assertEqual(r_zl.status_code, 302)
        zid = self.wyodrebnij_id_z_redirectu(r_zl.headers["Location"])
        self.assertEqual(self.status_zlecenia(zid), "przyjete")

        # 4) Blokada wysłania pustego kosztorysu
        r_empty = mechanik.post(f"/zlecenia/{zid}/wyslij-kosztorys", follow_redirects=True)
        self.assertIn("co najmniej jedną planowaną usługę lub część", r_empty.data.decode("utf-8"))
        self.assertEqual(self.status_zlecenia(zid), "przyjete")

        # 5) Blokada niekompatybilnej części (#5 Filtr 1.5 TSI nie pasuje do Audi ALT)
        r_incomp = mechanik.post(
            f"/zlecenia/{zid}/czesci/dodaj",
            data={"czesc_id": "5", "ilosc": "1"},
            follow_redirects=True,
        )
        self.assertIn("nie jest kompatybilna", r_incomp.data.decode("utf-8"))
        self.assertEqual(self.query_one("SELECT COUNT(*) FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": zid})[0], 0)

        # 5b) Lista „Mechanik przypisany” zawiera wyłącznie mechaników tej placówki, a backend odrzuca inne stanowiska
        r_szcz = mechanik.get(f"/zlecenia/{zid}")
        self.assertEqual(r_szcz.status_code, 200)
        html_szcz = r_szcz.data.decode("utf-8")
        m_sel = re.search(r'<select name="mechanik_id">(.*?)</select>', html_szcz, re.DOTALL)
        self.assertIsNotNone(m_sel)
        select_html = m_sel.group(1)
        mech_s1 = self.query_all(
            "SELECT id, imie, nazwisko FROM pracownicy WHERE serwis_id = 1 AND stanowisko_id = 4"
        )
        nie_mech_s1 = self.query_all(
            "SELECT id, imie, nazwisko FROM pracownicy WHERE serwis_id = 1 AND stanowisko_id != 4"
        )
        self.assertTrue(mech_s1)
        self.assertTrue(nie_mech_s1)
        for _pid, imie, nazwisko in mech_s1:
            self.assertIn(f"{imie} {nazwisko}", select_html)
        for _pid, imie, nazwisko in nie_mech_s1:
            self.assertNotIn(f"{imie} {nazwisko}", select_html)

        r_bad_mech = mechanik.post(
            f"/zlecenia/{zid}/uslugi/dodaj",
            data={"usluga_id": "1", "planowane_rbg": "0.75", "mechanik_id": str(nie_mech_s1[0][0])},
            follow_redirects=True,
        )
        self.assertIn("nie jest mechanikiem tej placówki", r_bad_mech.data.decode("utf-8"))
        self.assertEqual(self.query_one("SELECT COUNT(*) FROM zlecenia_pozycje_uslug WHERE zlecenie_id = :z", {"z": zid})[0], 0)

        # 6) Dodanie usługi #1, próba duplikatu -> ostrzeżenie -> świadome potwierdzenie
        self.assertEqual(mechanik.post(f"/zlecenia/{zid}/uslugi/dodaj", data={"usluga_id": "1", "planowane_rbg": "0.75"}).status_code, 302)
        r_dup = mechanik.post(
            f"/zlecenia/{zid}/uslugi/dodaj",
            data={"usluga_id": "1", "planowane_rbg": "0.75"},
            follow_redirects=True,
        )
        self.assertIn("jest już dodana do tego zlecenia", r_dup.data.decode("utf-8"))
        self.assertEqual(self.query_one("SELECT COUNT(*) FROM zlecenia_pozycje_uslug WHERE zlecenie_id = :z", {"z": zid})[0], 1)

        mechanik.post(
            f"/zlecenia/{zid}/uslugi/dodaj",
            data={"usluga_id": "1", "planowane_rbg": "0.50", "potwierdz_duplikat": "1"},
        )
        self.assertEqual(self.query_one("SELECT COUNT(*) FROM zlecenia_pozycje_uslug WHERE zlecenie_id = :z", {"z": zid})[0], 2)

        # Kompatybilna część #1 (dostępna lokalnie w Centrali)
        self.assertEqual(mechanik.post(f"/zlecenia/{zid}/czesci/dodaj", data={"czesc_id": "1", "ilosc": "1"}).status_code, 302)
        stan_filtr_przed = self.stan_magazynu(1, 1)[0]

        # Wysłanie kosztorysu -> do_akceptacji; blokada wykonania/pobrania przed akceptacją
        mechanik.post(f"/zlecenia/{zid}/wyslij-kosztorys")
        self.assertEqual(self.status_zlecenia(zid), "do_akceptacji")

        u_ids = [r[0] for r in self.query_all("SELECT id FROM zlecenia_pozycje_uslug WHERE zlecenie_id = :z ORDER BY id", {"z": zid})]
        c_id = self.query_one("SELECT id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": zid})[0]
        r_blk_u = mechanik.post(f"/zlecenia/{zid}/uslugi/{u_ids[0]}/wykonaj", data={"przepracowane_rbg": "1.0"}, follow_redirects=True)
        self.assertIn("przed jej zatwierdzeniem przez klienta", r_blk_u.data.decode("utf-8"))
        r_blk_c = mechanik.post(f"/zlecenia/{zid}/czesci/{c_id}/pobierz", follow_redirects=True)
        self.assertIn("najpierw zatwierdzona przez klienta", r_blk_c.data.decode("utf-8"))

        # 7) Klient aktywuje konto pierwszym logowaniem przez telefon i zatwierdza kosztorys -> zero MM/dostaw
        klient = self.aktywuj_klienta_przez_telefon("500 123 456", "transcargo")
        self.assertEqual(klient.post(f"/moje-zlecenie/{zid}/zatwierdz").status_code, 302)
        self.assertEqual(self.status_zlecenia(zid), "w_trakcie")
        cz_row = self.query_one("SELECT status, przesuniecie_id, dostawa_id FROM zlecenia_uzyte_czesci WHERE id = :id", {"id": c_id})
        self.assertEqual(cz_row, ("planowana", None, None))

        # 8) Mechanik wykonuje pierwszą usługę, następnie dodaje ANEKS #1 (usługa #3) -> powrót na do_akceptacji
        mechanik.post(f"/zlecenia/{zid}/uslugi/{u_ids[0]}/wykonaj", data={"przepracowane_rbg": "0.80"})
        mechanik.post(f"/zlecenia/{zid}/uslugi/dodaj", data={"usluga_id": "3", "planowane_rbg": "1.00"})
        self.assertEqual(self.status_zlecenia(zid), "do_akceptacji")

        # Klient odrzuca wyłącznie ANEKS #1 -> stare pozycje zachowane, powrót na w_trakcie
        klient.post(f"/moje-zlecenie/{zid}/odrzuc-propozycje")
        self.assertEqual(self.status_zlecenia(zid), "w_trakcie")
        self.assertEqual(self.query_one("SELECT COUNT(*) FROM zlecenia_pozycje_uslug WHERE zlecenie_id = :z", {"z": zid})[0], 2)

        # 9) Mechanik dodaje ANEKS #2 (usługa #4) -> klient zatwierdza -> realizacja całości -> gotowe
        mechanik.post(f"/zlecenia/{zid}/uslugi/dodaj", data={"usluga_id": "4", "planowane_rbg": "1.00"})
        self.assertEqual(self.status_zlecenia(zid), "do_akceptacji")
        klient.post(f"/moje-zlecenie/{zid}/zatwierdz")
        self.assertEqual(self.status_zlecenia(zid), "w_trakcie")

        wszystkie_u = [r[0] for r in self.query_all("SELECT id FROM zlecenia_pozycje_uslug WHERE zlecenie_id = :z AND NOT wykonana", {"z": zid})]
        for uid in wszystkie_u:
            mechanik.post(f"/zlecenia/{zid}/uslugi/{uid}/wykonaj", data={"przepracowane_rbg": "1.00"})
        mechanik.post(f"/zlecenia/{zid}/czesci/{c_id}/pobierz")
        self.assertEqual(self.status_zlecenia(zid), "gotowe")
        self.assertEqual(self.stan_magazynu(1, 1)[0], stan_filtr_przed - Decimal("1.000"))

        # 10) Doradca wydaje pojazd -> wydane -> blokada zmian -> raport przychodów zawiera kwotę zlecenia
        doradca.post(f"/zlecenia/{zid}/wydaj")
        self.assertEqual(self.status_zlecenia(zid), "wydane")

        r_closed = mechanik.post(f"/zlecenia/{zid}/uslugi/dodaj", data={"usluga_id": "2", "planowane_rbg": "1.0"}, follow_redirects=True)
        self.assertIn("zamkniętym lub anulowanym zleceniu", r_closed.data.decode("utf-8"))

        koszt_z = Decimal(self.query_one("SELECT koszt_calkowity FROM v_podsumowanie_zlecen WHERE zlecenie_id = :z", {"z": zid})[0])
        self.assertEqual(koszt_z, Decimal("120.00") + Decimal("120.00") + Decimal("180.00") + Decimal("45.00"))
        przychod_s1 = Decimal(self.query_one("SELECT przychod_calkowity FROM fn_raport_przychodow_serwisu() WHERE serwis_id = 1")[0])
        # Seed #2 (wydane): 200.00 + 185.00 = 385.00
        self.assertEqual(przychod_s1, Decimal("385.00") + koszt_z)
        self.assertEqual(kierownik.get("/").status_code, 200)

    def test_pipeline_2_logistyka_mm_czesciowy_nadmiar_i_odrzucenie(self) -> None:
        """2A: Pełne auto-MM; 2B: Częściowy nadmiar (MM + dostawa zewn. w obu kolejnościach odbioru); 2C: Odrzucenie MM ze zlecenia."""
        klient2 = self.client_for("klient2")
        mag1 = self.client_for("magazynier")
        mag2 = self.client_for("magazynier2")
        mech2 = self.client_for("mechanik2")

        # --- 2A: Pełne MM (seedowe zlecenie #3 w Filii Południe na 1 kpl Klocków Brembo #2) ---
        # Po starcie init.sql auto-uzupełnienie wysłało już MM #1 (2 kpl) z Centrali (8->6) do Filii Południe (0/2).
        # Najpierw wyzerujemy MM #1 przez odbiór -> Filia Południe ma 2/2, Centrala ma 6/2.
        # Następnie dołóżmy aneks lub użyjmy #3: tu sprawdzimy pełne MM na nowym zleceniu gdy w Filii Południe jest 0 wolnych.
        mm_seed_id = self.query_one(
            """
            SELECT pm.id FROM przesuniecia_magazynowe pm
            JOIN przesuniecia_magazynowe_pozycje pmp ON pmp.przesuniecie_id = pm.id
            WHERE pm.serwis_docelowy_id = 2 AND pmp.czesc_id = 2
            """
        )[0]
        # Zanim MM #1 dotrze, w Filii Południe jest 0 szt. -> akceptacja #3 powinna pobrać 1 kpl przez auto-MM z Centrali (6 -> 5)!
        self.assertEqual(self.stan_magazynu(1, 2), (Decimal("6.000"), Decimal("2.000")))
        self.assertEqual(self.stan_magazynu(2, 2), (Decimal("0.000"), Decimal("2.000")))
        klient2.post("/moje-zlecenie/3/zatwierdz")
        self.assertEqual(self.status_zlecenia(3), "oczekuje_na_czesci")
        # Natychmiastowy rozchód w Centrali: 6 -> 5 (nie schodzi poniżej min=2)
        self.assertEqual(self.stan_magazynu(1, 2), (Decimal("5.000"), Decimal("2.000")))
        zuc3 = self.query_one("SELECT status, przesuniecie_id, dostawa_id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = 3")
        self.assertEqual(zuc3[0], "zamowiona_mm")
        self.assertIsNotNone(zuc3[1])
        self.assertIsNone(zuc3[2])

        # Magazynier2 widzi przycisk odbioru bezpośrednio na /magazyn/stany?serwis=2 i odbiera oba MM
        h_mag2 = mag2.get("/magazyn/stany?serwis=2").data.decode("utf-8")
        self.assertIn("Potwierdź odbiór MM", h_mag2)
        mag2.post(f"/logistyka/przesuniecia/{mm_seed_id}/odbierz", data={"next": "/magazyn/stany?serwis=2"})
        mag2.post(f"/logistyka/przesuniecia/{zuc3[1]}/odbierz", data={"next": "/magazyn/stany?serwis=2"})
        self.assertEqual(self.status_zlecenia(3), "w_trakcie")
        self.assertEqual(self.stan_magazynu(2, 2)[0], Decimal("3.000"))

        c3_id = self.query_one("SELECT id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = 3")[0]
        mech2.post(f"/zlecenia/3/czesci/{c3_id}/pobierz")
        self.assertEqual(self.stan_magazynu(2, 2)[0], Decimal("2.000"))

        # --- 2B: Częściowy nadmiar (5 szt. części #5 Filtr 1.5 TSI w Filii Południe, Centrala 6/4 -> nadmiar=2) ---
        self.exec_sql("UPDATE magazyn_stany SET stan_minimalny = 4 WHERE serwis_id = 1 AND czesc_id = 5")
        self.exec_sql("INSERT INTO zlecenia (pojazd_id, klient_id, serwis_id, doradca_id, przebieg_przy_przyjeciu, status, kosztorys_zatwierdzony) VALUES (3, 3, 2, 4, 45000, 'do_akceptacji', FALSE)")
        z_part_id = self.query_one("SELECT MAX(id) FROM zlecenia")[0]
        self.exec_sql("INSERT INTO zlecenia_uzyte_czesci (zlecenie_id, czesc_id, ilosc, cena_sprzedazy_jednostkowa, status, zatwierdzona) VALUES (:z, 5, 5.000, 52.00, 'planowana', FALSE)", {"z": z_part_id})
        self.exec_sql("CALL sp_zatwierdz_kosztorys(:z)", {"z": z_part_id})

        self.assertEqual(self.stan_magazynu(1, 5), (Decimal("4.000"), Decimal("4.000")))
        zuc_p = self.query_one("SELECT status, przesuniecie_id, dostawa_id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": z_part_id})
        self.assertEqual(zuc_p[0], "zamowiona_dostawa")
        self.assertEqual(Decimal(self.query_one("SELECT ilosc FROM przesuniecia_magazynowe_pozycje WHERE przesuniecie_id = :m", {"m": zuc_p[1]})[0]), Decimal("2.000"))
        self.assertEqual(Decimal(self.query_one("SELECT ilosc_zamowiona FROM dostawy_pozycje WHERE dostawa_id = :d", {"d": zuc_p[2]})[0]), Decimal("3.000"))

        # Odbiór dostawy jako pierwszy -> nadal czeka na MM ('zamowiona_mm')
        mag2.post(f"/logistyka/dostawy/{zuc_p[2]}/przyjmij")
        self.assertEqual(self.query_one("SELECT status FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": z_part_id})[0], "zamowiona_mm")
        self.assertEqual(self.status_zlecenia(z_part_id), "oczekuje_na_czesci")
        # Odbiór MM jako drugi -> dopiero teraz 'planowana' i 'w_trakcie'
        mag2.post(f"/logistyka/przesuniecia/{zuc_p[1]}/odbierz")
        self.assertEqual(self.query_one("SELECT status FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": z_part_id})[0], "planowana")
        self.assertEqual(self.status_zlecenia(z_part_id), "w_trakcie")
        self.assertEqual(self.stan_magazynu(2, 5)[0], Decimal("5.000"))

        # --- 2B (odwrotna kolejność): MM odebrane pierwsze, dostawa druga ---
        self.exec_sql("UPDATE magazyn_stany SET ilosc = 6, stan_minimalny = 4 WHERE serwis_id = 1 AND czesc_id = 5")
        self.exec_sql("INSERT INTO zlecenia (pojazd_id, klient_id, serwis_id, doradca_id, przebieg_przy_przyjeciu, status, kosztorys_zatwierdzony) VALUES (3, 3, 2, 4, 45500, 'do_akceptacji', FALSE)")
        z_rev_id = self.query_one("SELECT MAX(id) FROM zlecenia")[0]
        self.exec_sql("INSERT INTO zlecenia_uzyte_czesci (zlecenie_id, czesc_id, ilosc, cena_sprzedazy_jednostkowa, status, zatwierdzona) VALUES (:z, 5, 5.000, 52.00, 'planowana', FALSE)", {"z": z_rev_id})
        self.exec_sql("CALL sp_zatwierdz_kosztorys(:z)", {"z": z_rev_id})
        zuc_rev = self.query_one("SELECT status, przesuniecie_id, dostawa_id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": z_rev_id})
        # Odbiór MM jako pierwszy -> pozycja nadal czeka na dostawę ('zamowiona_dostawa')
        mag2.post(f"/logistyka/przesuniecia/{zuc_rev[1]}/odbierz")
        self.assertEqual(self.query_one("SELECT status FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": z_rev_id})[0], "zamowiona_dostawa")
        self.assertEqual(self.status_zlecenia(z_rev_id), "oczekuje_na_czesci")
        # Odbiór dostawy jako drugi -> dopiero teraz 'planowana' i 'w_trakcie'
        mag2.post(f"/logistyka/dostawy/{zuc_rev[2]}/przyjmij")
        self.assertEqual(self.query_one("SELECT status FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": z_rev_id})[0], "planowana")
        self.assertEqual(self.status_zlecenia(z_rev_id), "w_trakcie")
        self.assertEqual(self.stan_magazynu(2, 5)[0], Decimal("10.000"))

        # --- 2C: Odrzucenie MM powiązanego z aktywnym zleceniem -> auto dostawa awaryjna zamiast martwego 'planowana' ---
        # Centrala ma 4 szt. #5 (ustawiamy min=2 -> nadmiar=2). Filia Południe ma 10 szt. (z czego 10 zarezerwowane -> wolny stan = 0!)
        self.exec_sql("UPDATE magazyn_stany SET stan_minimalny = 2 WHERE serwis_id = 1 AND czesc_id = 5")
        self.exec_sql("INSERT INTO zlecenia (pojazd_id, klient_id, serwis_id, doradca_id, przebieg_przy_przyjeciu, status, kosztorys_zatwierdzony) VALUES (3, 3, 2, 4, 46000, 'do_akceptacji', FALSE)")
        z_rej_id = self.query_one("SELECT MAX(id) FROM zlecenia")[0]
        self.exec_sql("INSERT INTO zlecenia_uzyte_czesci (zlecenie_id, czesc_id, ilosc, cena_sprzedazy_jednostkowa, status, zatwierdzona) VALUES (:z, 5, 2.000, 52.00, 'planowana', FALSE)", {"z": z_rej_id})
        self.exec_sql("CALL sp_zatwierdz_kosztorys(:z)", {"z": z_rej_id})

        self.assertEqual(self.stan_magazynu(1, 5), (Decimal("2.000"), Decimal("2.000")))
        zuc_r = self.query_one("SELECT status, przesuniecie_id, dostawa_id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": z_rej_id})
        self.assertEqual(zuc_r[0], "zamowiona_mm")
        self.assertIsNotNone(zuc_r[1])

        # Magazynier2 odrzuca MM -> towar wraca do Centrali (2 -> 4), a dla zlecenia powstaje awaryjna dostawa zewnętrzna na 2 szt.
        r_rej = mag2.post(f"/logistyka/przesuniecia/{zuc_r[1]}/odrzuc", follow_redirects=False)
        self.assertEqual(r_rej.status_code, 302)
        self.assertEqual(self.stan_magazynu(1, 5), (Decimal("4.000"), Decimal("2.000")))

        zuc_r_after = self.query_one("SELECT status, przesuniecie_id, dostawa_id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": z_rej_id})
        self.assertEqual(zuc_r_after[0], "zamowiona_dostawa")
        self.assertIsNone(zuc_r_after[1])
        self.assertIsNotNone(zuc_r_after[2])
        self.assertEqual(self.status_zlecenia(z_rej_id), "oczekuje_na_czesci")
        d_qty = self.query_one("SELECT ilosc_zamowiona FROM dostawy_pozycje WHERE dostawa_id = :d", {"d": zuc_r_after[2]})[0]
        self.assertEqual(Decimal(d_qty), Decimal("2.000"))

        # Po przyjęciu dostawy awaryjnej zlecenie wraca na w_trakcie
        mag2.post(f"/logistyka/dostawy/{zuc_r_after[2]}/przyjmij")
        self.assertEqual(self.status_zlecenia(z_rej_id), "w_trakcie")
        self.assertEqual(self.stan_magazynu(2, 5)[0], Decimal("12.000"))
        self.assertEqual(mag1.get("/logistyka/").status_code, 200)

    def test_pipeline_3_biblioteka_czesci_sync_i_pobranie_ponizej_min(self) -> None:
        """Dodanie części przez magazyniera (sync min=0), edycja w sieci, oraz brak podwójnego domawiania przy pobraniu poniżej minimum."""
        mag1 = self.client_for("magazynier")
        mag2 = self.client_for("magazynier2")
        doradca = self.client_for("doradca")
        mechanik = self.client_for("mechanik")
        klient1 = self.client_for("klient")

        # 1) magazynier dodaje nową część #6 z 2 dostawcami, kompatybilnością i lokalnym min=3
        mag1.post(
            "/magazyn/czesci/dodaj",
            data={
                "next": "/magazyn/stany?serwis=1",
                "kategoria_id": "1",
                "nazwa": "Świeca NGK",
                "kod_producenta": "BKUR6ET-10",
                "jednostka_miary": "szt",
                "cena_sprzedazy_brutto": "40.00",
                "stan_minimalny": "3",
                "dostawca_id[]": ["1", "2"],
                "cena_zakupu_netto[]": ["25.00", "21.00"],
                "czas_dostawy_dni[]": ["2", "1"],
                "komp_marka[]": ["Audi"],
                "komp_model[]": ["A4 B6"],
                "komp_kod_silnika[]": ["ALT"],
                "komp_pojemnosc_cm3[]": ["1984"],
                "komp_rok_od[]": ["2001"],
                "komp_rok_do[]": ["2005"],
            },
        )
        cz6_id = self.query_one("SELECT id FROM czesci WHERE kod_producenta = 'BKUR6ET-10'")[0]
        self.assertEqual(self.stan_magazynu(1, cz6_id), (Decimal("0.000"), Decimal("3.000")))
        self.assertEqual(self.stan_magazynu(2, cz6_id), (Decimal("0.000"), Decimal("0.000")))

        # Centrala ma auto-dostawę na 3 szt. u tańszego Auto Partner (21.00 zł); Filia Południe zero zamówień
        d6 = self.query_all(
            "SELECT d.id, d.dostawca_id, dp.ilosc_zamowiona, dp.cena_zakupu_netto FROM dostawy d JOIN dostawy_pozycje dp ON dp.dostawa_id=d.id WHERE d.serwis_id=1 AND dp.czesc_id=:c",
            {"c": cz6_id},
        )
        self.assertEqual(len(d6), 1)
        self.assertEqual((d6[0][1], Decimal(d6[0][2]), Decimal(d6[0][3])), (2, Decimal("3.000"), Decimal("21.00")))
        self.assertEqual(len(self.query_all("SELECT d.id FROM dostawy d JOIN dostawy_pozycje dp ON dp.dostawa_id=d.id WHERE d.serwis_id=2 AND dp.czesc_id=:c", {"c": cz6_id})), 0)

        # 1b) magazynier2 widzi nową część z biblioteki na /magazyn/stany, ale TYLKO swoje stany i minimum (0.000), bez przełącznika filii
        r_m2_stany = mag2.get("/magazyn/stany")
        self.assertEqual(r_m2_stany.status_code, 200)
        h_m2_stany = r_m2_stany.data.decode("utf-8")
        self.assertIn("Świeca NGK", h_m2_stany)
        self.assertNotIn('<select name="serwis">', h_m2_stany)
        self.assertNotIn("Wszystkie filie", h_m2_stany)
        karty = re.findall(r"<article\b[^>]*>.*?</article>", h_m2_stany, re.DOTALL)
        karta_html = next(
            (k for k in karty if "Świeca NGK" in k and "Stan lokalny:" in k),
            None,
        )
        self.assertIsNotNone(karta_html)
        self.assertIn("Stan lokalny: 0.000 szt", karta_html)
        self.assertIn('name="stan_minimalny" value="0.000"', karta_html)

        # 2) magazynier2 modyfikuje część -> zsynchronizowane w Centrali bez zmiany lokalnych minimów
        mag2.post(
            f"/magazyn/czesci/{cz6_id}/edytuj",
            data={
                "next": "/magazyn/stany?serwis=2",
                "kategoria_id": "1",
                "nazwa": "Świeca NGK Laser",
                "kod_producenta": "BKUR6ET-10",
                "jednostka_miary": "szt",
                "cena_sprzedazy_brutto": "45.00",
            },
        )
        self.assertIn("Świeca NGK Laser", mag1.get("/magazyn/stany?serwis=1").data.decode("utf-8"))
        self.assertEqual(self.stan_magazynu(1, cz6_id)[1], Decimal("3.000"))
        self.assertEqual(self.stan_magazynu(2, cz6_id)[1], Decimal("0.000"))

        # 3) Odbiór dostawy 3 szt. w Centrali -> stan 3/3
        mag1.post(f"/logistyka/dostawy/{d6[0][0]}/przyjmij")
        self.assertEqual(self.stan_magazynu(1, cz6_id), (Decimal("3.000"), Decimal("3.000")))

        # 4) REGRESJA BUG #1: mechanik pobiera 1 szt. -> stan spada 3 -> 2 < 3 -> musi domówić DOKŁADNIE 1 szt. (nie 2!)
        r_zl = doradca.post("/zlecenia/nowe", data={"pojazd_id": "1", "klient_id": "1", "przebieg_przy_przyjeciu": "216000"}, follow_redirects=False)
        zid = self.wyodrebnij_id_z_redirectu(r_zl.headers["Location"])
        mechanik.post(f"/zlecenia/{zid}/czesci/dodaj", data={"czesc_id": str(cz6_id), "ilosc": "1"})
        mechanik.post(f"/zlecenia/{zid}/wyslij-kosztorys")
        klient1.post(f"/moje-zlecenie/{zid}/zatwierdz")
        poz_id = self.query_one("SELECT id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": zid})[0]
        mechanik.post(f"/zlecenia/{zid}/czesci/{poz_id}/pobierz")

        self.assertEqual(self.stan_magazynu(1, cz6_id), (Decimal("2.000"), Decimal("3.000")))
        d6_after = self.query_all(
            "SELECT dp.ilosc_zamowiona FROM dostawy d JOIN dostawy_pozycje dp ON dp.dostawa_id=d.id WHERE d.serwis_id=1 AND dp.czesc_id=:c AND d.status='zamowione'",
            {"c": cz6_id},
        )
        self.assertEqual(len(d6_after), 1)
        self.assertEqual(Decimal(d6_after[0][0]), Decimal("1.000"), f"Podwójnie policzone zapotrzebowanie! Zamówiono: {d6_after}")

    def test_pipeline_4_anulowanie_zwrot_czesci_i_pusty_kosztorys(self) -> None:
        """4A: Wycofanie klienta; 4B: Anulowanie w trakcie ze zwrotem części; 4C: Usunięcie wszystkich pozycji -> powrót na przyjete + blokada zatwierdzenia."""
        doradca = self.client_for("doradca")
        mechanik = self.client_for("mechanik")
        klient1 = self.client_for("klient")

        # --- 4A: Klient wycofuje zlecenie #1 w stanie do_akceptacji ---
        klient1.post("/moje-zlecenie/1/anuluj")
        self.assertEqual(self.status_zlecenia(1), "anulowane")

        # --- 4B: W trakcie naprawy klient nie może anulować, robi to doradca ze zwrotem pobranej części ---
        r_zl = doradca.post("/zlecenia/nowe", data={"pojazd_id": "1", "klient_id": "1", "przebieg_przy_przyjeciu": "217000"}, follow_redirects=False)
        zid = self.wyodrebnij_id_z_redirectu(r_zl.headers["Location"])
        stan_przed = self.stan_magazynu(1, 1)[0]
        mechanik.post(f"/zlecenia/{zid}/uslugi/dodaj", data={"usluga_id": "1", "planowane_rbg": "0.75"})
        mechanik.post(f"/zlecenia/{zid}/czesci/dodaj", data={"czesc_id": "1", "ilosc": "2"})
        mechanik.post(f"/zlecenia/{zid}/wyslij-kosztorys")
        klient1.post(f"/moje-zlecenie/{zid}/zatwierdz")
        cid = self.query_one("SELECT id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": zid})[0]
        mechanik.post(f"/zlecenia/{zid}/czesci/{cid}/pobierz")
        self.assertEqual(self.stan_magazynu(1, 1)[0], stan_przed - Decimal("2.000"))
        self.assertEqual(self.status_zlecenia(zid), "w_trakcie")

        r_kl_blk = klient1.post(f"/moje-zlecenie/{zid}/anuluj", follow_redirects=True)
        self.assertIn("Nie można samodzielnie wycofać zlecenia", r_kl_blk.data.decode("utf-8"))
        self.assertEqual(self.status_zlecenia(zid), "w_trakcie")

        doradca.post(f"/zlecenia/{zid}/anuluj")
        self.assertEqual(self.status_zlecenia(zid), "anulowane")
        self.assertEqual(self.stan_magazynu(1, 1)[0], stan_przed)

        # --- 4C: REGRESJA BUG #4: usunięcie wszystkich pozycji z wysłanego kosztorysu -> auto powrót na 'przyjete' ---
        r_zl2 = doradca.post("/zlecenia/nowe", data={"pojazd_id": "1", "klient_id": "1", "przebieg_przy_przyjeciu": "217500"}, follow_redirects=False)
        zid2 = self.wyodrebnij_id_z_redirectu(r_zl2.headers["Location"])
        mechanik.post(f"/zlecenia/{zid2}/uslugi/dodaj", data={"usluga_id": "1", "planowane_rbg": "0.75"})
        mechanik.post(f"/zlecenia/{zid2}/wyslij-kosztorys")
        self.assertEqual(self.status_zlecenia(zid2), "do_akceptacji")

        uid2 = self.query_one("SELECT id FROM zlecenia_pozycje_uslug WHERE zlecenie_id = :z", {"z": zid2})[0]
        mechanik.post(f"/zlecenia/{zid2}/uslugi/{uid2}/usun")
        self.assertEqual(self.status_zlecenia(zid2), "przyjete")

        # Bezpośrednia próba zatwierdzenia pustego kosztorysu w DB też jest zablokowana
        self.exec_sql("UPDATE zlecenia SET status = 'do_akceptacji' WHERE id = :z", {"z": zid2})
        r_z_empty = klient1.post(f"/moje-zlecenie/{zid2}/zatwierdz", follow_redirects=True)
        self.assertIn("pustego kosztorysu", r_z_empty.data.decode("utf-8"))
        self.assertEqual(self.status_zlecenia(zid2), "do_akceptacji")

    def test_pipeline_5_wielowlasnosc_vin_i_anonimizacja_historii(self) -> None:
        """Łańcuch 3 właścicieli VIN + 2 auta u 1 klienta + anulowane zlecenie nie przesuwa granicy historii + anonimizacja."""
        doradca = self.client_for("doradca")
        mechanik = self.client_for("mechanik")
        klient1 = self.client_for("klient")

        # Na /klienci/pojazdy nie ma kolumny/pola Właściciel; na /zlecenia/ są wyszukiwarki live i pole nr_rejestracyjny
        h_poj = doradca.get("/klienci/pojazdy").data.decode("utf-8")
        self.assertNotIn("Właściciel", h_poj)
        h_zl = doradca.get("/zlecenia/").data.decode("utf-8")
        self.assertIn('id="szukaj-pojazd"', h_zl)
        self.assertIn('id="szukaj-klient"', h_zl)
        self.assertIn('name="nr_rejestracyjny"', h_zl)

        # klient1 może mieć zlecenia na 2 różne auta (dodajemy Ford Focus bez pola Właściciel + zlecenie)
        doradca.post(
            "/klienci/pojazdy/dodaj",
            data={"vin": "WF0XXXTTGX1234567", "nr_rejestracyjny": "DW 2222B", "marka": "Ford", "model": "Focus", "rok_produkcji": "2019"},
        )
        ford_id = self.query_one("SELECT id FROM pojazdy WHERE vin = 'WF0XXXTTGX1234567'")[0]
        r_zf = doradca.post(
            "/zlecenia/nowe",
            data={"pojazd_id": str(ford_id), "klient_id": "1", "nr_rejestracyjny": "DW 2222B", "przebieg_przy_przyjeciu": "55000"},
            follow_redirects=False,
        )
        self.assertEqual(r_zf.status_code, 302)
        self.assertEqual(len(self.query_all("SELECT DISTINCT pojazd_id FROM zlecenia WHERE klient_id = 1")), 2)
        self.assertIn("WF0XXXTTGX1234567", klient1.get("/").data.decode("utf-8"))

        # Duplikat VIN zwraca ostrzeżenie zamiast błędu SQL
        r_dup_vin = doradca.post(
            "/klienci/pojazdy/dodaj",
            data={"vin": "WF0XXXTTGX1234567", "nr_rejestracyjny": "DW 0000Z", "marka": "Ford", "model": "Focus", "rok_produkcji": "2019"},
            follow_redirects=True,
        )
        self.assertIn("już istnieje w bazie", r_dup_vin.data.decode("utf-8"))

        # klient1 kończy zlecenie #1 (215400 km, 475.00 zł)
        klient1.post("/moje-zlecenie/1/zatwierdz")
        for (uid,) in self.query_all("SELECT id FROM zlecenia_pozycje_uslug WHERE zlecenie_id = 1"):
            mechanik.post(f"/zlecenia/1/uslugi/{uid}/wykonaj", data={"przepracowane_rbg": "1.0"})
        for (cid,) in self.query_all("SELECT id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = 1"):
            mechanik.post(f"/zlecenia/1/czesci/{cid}/pobierz")
        doradca.post("/zlecenia/1/wydaj")

        # Klient #3 (Auto-Flota, tel. 71 400 50 60) aktywuje konto samodzielnie + zlecenie na Audi (225000 km) z aktualizacją nr rej.!
        klient3 = self.aktywuj_klienta_przez_telefon("71 400 50 60", "klient3")
        r_z4 = doradca.post(
            "/zlecenia/nowe",
            data={
                "pojazd_id": "1",
                "klient_id": "3",
                "nr_rejestracyjny": "DW 5555N",
                "przebieg_przy_przyjeciu": "225000",
            },
            follow_redirects=False,
        )
        z4 = self.wyodrebnij_id_z_redirectu(r_z4.headers["Location"])
        self.assertEqual(self.query_one("SELECT nr_rejestracyjny FROM pojazdy WHERE id = 1")[0], "DW 5555N")
        self.assertEqual(self.query_one("SELECT nr_rejestracyjny FROM v_podsumowanie_zlecen WHERE zlecenie_id = :z", {"z": z4})[0], "DW 5555N")
        self.assertIn("DW 5555N", doradca.get("/klienci/pojazdy").data.decode("utf-8"))
        mechanik.post(f"/zlecenia/{z4}/uslugi/dodaj", data={"usluga_id": "3", "planowane_rbg": "1.0"})
        mechanik.post(f"/zlecenia/{z4}/wyslij-kosztorys")
        klient3.post(f"/moje-zlecenie/{z4}/zatwierdz")
        u4 = self.query_one("SELECT id FROM zlecenia_pozycje_uslug WHERE zlecenie_id = :z", {"z": z4})[0]
        mechanik.post(f"/zlecenia/{z4}/uslugi/{u4}/wykonaj", data={"przepracowane_rbg": "1.0"})
        doradca.post(f"/zlecenia/{z4}/wydaj")

        # Klient #4 (Anna Nowa, sam telefon) aktywuje konto + ANULOWANE zlecenie #5 (NIE może odblokować historii #1 ani #4!)
        doradca.post("/klienci/dodaj", data={"imie": "Anna", "nazwisko": "Nowa", "telefon": "509 000 111"})
        k4_id = self.query_one("SELECT id FROM klienci WHERE telefon = '509 000 111'")[0]
        klient4 = self.aktywuj_klienta_przez_telefon("509 000 111", "klient4")

        r_z5 = doradca.post("/zlecenia/nowe", data={"pojazd_id": "1", "klient_id": str(k4_id), "przebieg_przy_przyjeciu": "230000"}, follow_redirects=False)
        z5 = self.wyodrebnij_id_z_redirectu(r_z5.headers["Location"])
        klient4.post(f"/moje-zlecenie/{z5}/anuluj")
        self.assertEqual(self.status_zlecenia(z5), "anulowane")
        self.assertEqual(klient4.get("/moje-zlecenie/1").status_code, 403)
        self.assertEqual(klient4.get(f"/moje-zlecenie/{z4}").status_code, 403)

        # Nowe nieanulowane zlecenie #6 (240000 km) -> dopiero ono odblokowuje zanonimizowaną historię #1 i #4
        r_z6 = doradca.post("/zlecenia/nowe", data={"pojazd_id": "1", "klient_id": str(k4_id), "przebieg_przy_przyjeciu": "240000"}, follow_redirects=False)
        z6 = self.wyodrebnij_id_z_redirectu(r_z6.headers["Location"])
        mechanik.post(f"/zlecenia/{z6}/uslugi/dodaj", data={"usluga_id": "4", "planowane_rbg": "1.0"})
        mechanik.post(f"/zlecenia/{z6}/wyslij-kosztorys")
        klient4.post(f"/moje-zlecenie/{z6}/zatwierdz")
        u6 = self.query_one("SELECT id FROM zlecenia_pozycje_uslug WHERE zlecenie_id = :z", {"z": z6})[0]
        mechanik.post(f"/zlecenia/{z6}/uslugi/{u6}/wykonaj", data={"przepracowane_rbg": "1.0"})
        doradca.post(f"/zlecenia/{z6}/wydaj")

        # Kontrola widoczności, anonimizacji i blokad POST
        self.assertEqual(klient1.get(f"/moje-zlecenie/{z4}").status_code, 403)
        self.assertEqual(klient1.get(f"/moje-zlecenie/{z6}").status_code, 403)
        self.assertEqual(klient3.get(f"/moje-zlecenie/{z6}").status_code, 403)
        self.assertEqual(klient3.post("/moje-zlecenie/1/anuluj").status_code, 403)

        h_k4 = klient4.get("/").data.decode("utf-8")
        self.assertIn("215400 km", h_k4)
        self.assertIn("225000 km", h_k4)
        self.assertIn("240000 km", h_k4)
        self.assertNotIn("Jan Kowalski", h_k4)
        self.assertNotIn("Auto-Flota", h_k4)
        self.assertNotIn("475.00", h_k4)
        self.assertNotIn("150.00", h_k4)

        h_k4_z1 = klient4.get("/moje-zlecenie/1").data.decode("utf-8")
        self.assertIn("Zanonimizowany wpis z historii serwisowej pojazdu.", h_k4_z1)
        self.assertNotIn("475.00", h_k4_z1)

    def test_pipeline_6_kolejka_fifo_mechanika(self) -> None:
        """FIFO na /: Z1 oczekujące na części i Z2 do akceptacji spadają na dół; po odbiorze części Z1 wraca przed Z3."""
        doradca = self.client_for("doradca")
        mechanik = self.client_for("mechanik")
        mag1 = self.client_for("magazynier")
        klient1 = self.client_for("klient")

        def otworz_i_wyslij(czesc_id: str | None = None) -> int:
            r = doradca.post("/zlecenia/nowe", data={"pojazd_id": "1", "klient_id": "1", "przebieg_przy_przyjeciu": "220000"}, follow_redirects=False)
            zid = self.wyodrebnij_id_z_redirectu(r.headers["Location"])
            mechanik.post(f"/zlecenia/{zid}/uslugi/dodaj", data={"usluga_id": "3", "planowane_rbg": "1.0"})
            if czesc_id:
                mechanik.post(f"/zlecenia/{zid}/czesci/dodaj", data={"czesc_id": czesc_id, "ilosc": "1"})
            mechanik.post(f"/zlecenia/{zid}/wyslij-kosztorys")
            return zid

        # Z1: z brakującą częścią #4 (Tarcze ATE -> auto-dostawa), Z2: czeka na akceptację, Z3: zatwierdzone lokalnie
        z1 = otworz_i_wyslij(czesc_id="4")
        z2 = otworz_i_wyslij()
        z3 = otworz_i_wyslij()

        klient1.post(f"/moje-zlecenie/{z1}/zatwierdz")
        klient1.post(f"/moje-zlecenie/{z3}/zatwierdz")

        self.assertEqual(self.status_zlecenia(z1), "oczekuje_na_czesci")
        self.assertEqual(self.status_zlecenia(z2), "do_akceptacji")
        self.assertEqual(self.status_zlecenia(z3), "w_trakcie")

        def sekcje(html: str) -> tuple[list[int], list[int]]:
            parts = html.split("Odłożone na później")
            aktywne = [int(x) for x in re.findall(r"/zlecenia/(\d+)", parts[0])]
            odlozone = [int(x) for x in re.findall(r"/zlecenia/(\d+)", parts[1])] if len(parts) > 1 else []
            # Zachowaj kolejność pierwszego wystąpienia bez duplikatów
            dedup = lambda seq: list(dict.fromkeys(seq))
            return dedup(aktywne), dedup(odlozone)

        akt_1, odl_1 = sekcje(mechanik.get("/?zakres=filia").data.decode("utf-8"))
        self.assertIn(z3, akt_1)
        self.assertNotIn(z1, akt_1)
        self.assertNotIn(z2, akt_1)
        self.assertIn(z1, odl_1)
        self.assertIn(z2, odl_1)

        # Przyjęcie dostawy dla Z1 -> Z1 wraca do aktywnej kolejki PRZED Z3 (starsza data przyjęcia!)
        dost_id = self.query_one("SELECT dostawa_id FROM zlecenia_uzyte_czesci WHERE zlecenie_id = :z", {"z": z1})[0]
        mag1.post(f"/logistyka/dostawy/{dost_id}/przyjmij")
        self.assertEqual(self.status_zlecenia(z1), "w_trakcie")

        akt_2, odl_2 = sekcje(mechanik.get("/?zakres=filia").data.decode("utf-8"))
        self.assertIn(z1, akt_2)
        self.assertIn(z3, akt_2)
        self.assertLess(akt_2.index(z1), akt_2.index(z3), f"FIFO naruszone! Kolejność: {akt_2}")
        self.assertNotIn(z1, odl_2)
        self.assertIn(z2, odl_2)

    def test_pipeline_7_macierz_rbac_izolacja_filii_i_nowa_placowka(self) -> None:
        """RBAC dla 6 ról, izolacja między filiami 1 vs 2 oraz auto-synchronizacja magazynu po dodaniu nowej placówki."""
        klient = self.client_for("klient")
        mechanik = self.client_for("mechanik")
        doradca = self.client_for("doradca")
        mag1 = self.client_for("magazynier")
        kierownik = self.client_for("kierownik")
        admin = self.client_for("admin")

        # Klient: brak dostępu do paneli pracowniczych
        for path in ("/zlecenia/", "/klienci/", "/magazyn/stany", "/logistyka/", "/organizacja/"):
            self.assertEqual(klient.get(path).status_code, 403, path)

        # Mechanik: brak dostępu do magazynu, logistyki, klientów i organizacji
        for path in ("/magazyn/stany", "/magazyn/", "/logistyka/", "/klienci/", "/organizacja/"):
            self.assertEqual(mechanik.get(path).status_code, 403, path)
        self.assertEqual(mechanik.get("/zlecenia/1").status_code, 200)

        # Doradca: ma klientów i zlecenia filii 1; brak logistyki, katalogu, organizacji
        self.assertEqual(doradca.get("/klienci/").status_code, 200)
        self.assertEqual(doradca.get("/zlecenia/1").status_code, 200)
        for path in ("/magazyn/stany", "/logistyka/", "/organizacja/", "/organizacja/pracownicy"):
            self.assertEqual(doradca.get(path).status_code, 403, path)

        # Magazynier: ma stany i logistykę; brak zleceń, klientów, organizacji, katalogu admina
        for path in ("/magazyn/stany", "/logistyka/", "/logistyka/przesuniecia", "/logistyka/dostawcy"):
            self.assertEqual(mag1.get(path).status_code, 200, path)
        for path in ("/zlecenia/", "/klienci/", "/magazyn/", "/organizacja/", "/organizacja/pracownicy"):
            self.assertEqual(mag1.get(path).status_code, 403, path)

        # Kierownik filii 1: ma dashboard, zlecenia, klientów, stany, logistykę, pracowników; brak /organizacja/ i /magazyn/
        for path in ("/", "/zlecenia/", "/klienci/", "/magazyn/stany", "/logistyka/", "/organizacja/pracownicy"):
            self.assertEqual(kierownik.get(path).status_code, 200, path)
        for path in ("/organizacja/", "/magazyn/"):
            self.assertEqual(kierownik.get(path).status_code, 403, path)

        # Izolacja filii: pracownicy filii 1 dostają 403 na zasoby filii 2 (zlecenie #3, dostawa #1, min. filii 2)
        for cl in (mechanik, doradca, kierownik):
            self.assertEqual(cl.get("/zlecenia/3").status_code, 403)
        self.assertEqual(mag1.post("/logistyka/dostawy/1/przyjmij").status_code, 403)
        self.assertEqual(mag1.post("/magazyn/stany/minimum", data={"serwis_id": "2", "czesc_id": "1", "stan_minimalny": "5"}).status_code, 403)
        for cl in (mag1, kierownik):
            self.assertEqual(cl.get("/magazyn/stany?serwis=2").status_code, 403)
            self.assertEqual(cl.get("/magazyn/stany?serwis=all").status_code, 403)
        h_mag1 = mag1.get("/magazyn/stany").data.decode("utf-8")
        self.assertNotIn('<select name="serwis">', h_mag1)
        self.assertNotIn("Wszystkie filie", h_mag1)

        # Admin: dostęp wszędzie + przełącznik filii w magazynie + spójna pojedyncza nawigacja bez zdublowanego .subnav
        for path in ("/", "/zlecenia/", "/klienci/", "/klienci/pojazdy", "/magazyn/", "/magazyn/stany", "/logistyka/", "/logistyka/przesuniecia", "/logistyka/dostawcy", "/organizacja/", "/organizacja/pracownicy"):
            r_adm = admin.get(path)
            self.assertEqual(r_adm.status_code, 200, path)
            html_adm = r_adm.data.decode("utf-8")
            self.assertNotIn('class="subnav"', html_adm, path)
            self.assertEqual(html_adm.count('aria-current="page"'), 1, path)
        for path in ("/magazyn/stany?serwis=all", "/magazyn/stany?serwis=2"):
            r_adm_st = admin.get(path)
            self.assertEqual(r_adm_st.status_code, 200, path)
            self.assertIn('<select name="serwis">', r_adm_st.data.decode("utf-8"))

        r_s = admin.post(
            "/organizacja/serwisy/dodaj",
            data={
                "nazwa": "Filia Północ",
                "miasto": "Wrocław",
                "adres": "ul. Żmigrodzka 10",
                "telefon": "71 300 30 40",
                "nip_filii": "8970010033",
            },
            follow_redirects=True,
        )
        self.assertEqual(r_s.status_code, 200)
        s3_id = self.query_one("SELECT id FROM serwisy WHERE nip_filii = '8970010033'")[0]
        rows_s3 = self.query_all("SELECT czesc_id, ilosc, stan_minimalny FROM magazyn_stany WHERE serwis_id = :s", {"s": s3_id})
        self.assertEqual(len(rows_s3), 5)
        self.assertTrue(all(Decimal(r[1]) == 0 and Decimal(r[2]) == 0 for r in rows_s3))

        # Edycja pracownika: kierownik filii 1 może edytować tylko swoich (bez roli admin i bez zmiany własnego stanowiska)
        r_ed_k = kierownik.post(
            "/organizacja/pracownicy/3/edytuj",
            data={
                "telefon": "699 100 200",
                "email": "pawel.klucz@serwis.pl",
                "stanowisko_id": "3",
                "stawka_godzinowa": "62.50",
            },
            follow_redirects=True,
        )
        self.assertEqual(r_ed_k.status_code, 200)
        self.assertIn("Zaktualizowano dane pracownika", r_ed_k.data.decode("utf-8"))
        p3 = self.query_one("SELECT telefon, email, stanowisko_id, stawka_godzinowa FROM pracownicy WHERE id = 3")
        self.assertEqual((p3[0], p3[1], p3[2], Decimal(p3[3])), ("699 100 200", "pawel.klucz@serwis.pl", 3, Decimal("62.50")))

        self.assertEqual(
            kierownik.post(
                "/organizacja/pracownicy/5/edytuj",
                data={"telefon": "600 000 000", "email": "", "stanowisko_id": "4", "stawka_godzinowa": "50.00"},
            ).status_code,
            403,
        )
        self.assertEqual(
            kierownik.post(
                "/organizacja/pracownicy/3/edytuj",
                data={"telefon": "699 100 200", "email": "pawel.klucz@serwis.pl", "stanowisko_id": "1", "stawka_godzinowa": "62.50"},
            ).status_code,
            403,
        )
        r_self_st = kierownik.post(
            "/organizacja/pracownicy/1/edytuj",
            data={"telefon": "601 111 222", "email": "kierownik@serwis.pl", "stanowisko_id": "4", "stawka_godzinowa": "75.00"},
            follow_redirects=True,
        )
        self.assertIn("Nie możesz zmienić własnego stanowiska", r_self_st.data.decode("utf-8"))
        self.assertEqual(self.query_one("SELECT stanowisko_id FROM pracownicy WHERE id = 1")[0], 2)

        for cl in (mag1, doradca, mechanik):
            self.assertEqual(
                cl.post(
                    "/organizacja/pracownicy/3/edytuj",
                    data={"telefon": "111 222 333", "email": "", "stanowisko_id": "4", "stawka_godzinowa": "99.00"},
                ).status_code,
                403,
            )

        # Admin może edytować pracownika z dowolnej filii
        r_ed_adm = admin.post(
            "/organizacja/pracownicy/5/edytuj",
            data={
                "telefon": "688 555 444",
                "email": "piotr.warsztat@serwis.pl",
                "stanowisko_id": "5",
                "stawka_godzinowa": "58.00",
            },
            follow_redirects=True,
        )
        self.assertEqual(r_ed_adm.status_code, 200)
        self.assertIn("Zaktualizowano dane pracownika", r_ed_adm.data.decode("utf-8"))
        p5 = self.query_one("SELECT telefon, email, stanowisko_id, stawka_godzinowa FROM pracownicy WHERE id = 5")
        self.assertEqual((p5[0], p5[1], p5[2], Decimal(p5[3])), ("688 555 444", "piotr.warsztat@serwis.pl", 5, Decimal("58.00")))

        # Zarządzanie dostawcami: magazynier dodaje, duplikat NIP odrzucany, edycja z terminem 0 dni, RBAC 403
        r_dost_add = mag1.post(
            "/logistyka/dostawcy/dodaj",
            data={
                "nazwa": "MotoHurt Test",
                "nip": "8995556677",
                "telefon": "71 222 33 44",
                "email": "kontakt@motohurt.pl",
                "termin_platnosci_dni": "21",
            },
            follow_redirects=True,
        )
        self.assertEqual(r_dost_add.status_code, 200)
        h_dost = r_dost_add.data.decode("utf-8")
        self.assertIn("MotoHurt Test", h_dost)
        self.assertIn("MotoHurt Test", mag1.get("/magazyn/stany").data.decode("utf-8"))
        dost_id = self.query_one("SELECT id FROM dostawcy WHERE nip = '8995556677'")[0]

        r_dost_dup = mag1.post(
            "/logistyka/dostawcy/dodaj",
            data={
                "nazwa": "Duplikat Hurt",
                "nip": "8995556677",
                "telefon": "71 000 00 00",
                "termin_platnosci_dni": "14",
            },
            follow_redirects=True,
        )
        self.assertEqual(r_dost_dup.status_code, 200)
        self.assertIn("Błąd dodawania dostawcy", r_dost_dup.data.decode("utf-8"))

        r_dost_ed = mag1.post(
            f"/logistyka/dostawcy/{dost_id}/edytuj",
            data={
                "nazwa": "MotoHurt Pro",
                "nip": "8995556688",
                "telefon": "71 999 88 77",
                "email": "pro@motohurt.pl",
                "termin_platnosci_dni": "0",
            },
            follow_redirects=True,
        )
        self.assertEqual(r_dost_ed.status_code, 200)
        h_dost_ed = r_dost_ed.data.decode("utf-8")
        self.assertIn("MotoHurt Pro", h_dost_ed)
        self.assertIn("0 dni", h_dost_ed)
        d_row = self.query_one(
            "SELECT nazwa, nip, telefon, email, termin_platnosci_dni FROM dostawcy WHERE id = :id",
            {"id": dost_id},
        )
        self.assertEqual(d_row, ("MotoHurt Pro", "8995556688", "71 999 88 77", "pro@motohurt.pl", 0))

        self.assertEqual(
            kierownik.post(
                f"/logistyka/dostawcy/{dost_id}/edytuj",
                data={"nazwa": "MotoHurt Pro", "nip": "8995556688", "telefon": "71 999 88 77", "email": "", "termin_platnosci_dni": "30"},
            ).status_code,
            302,
        )
        self.assertEqual(
            admin.post(
                f"/logistyka/dostawcy/{dost_id}/edytuj",
                data={"nazwa": "MotoHurt Pro", "nip": "8995556688", "telefon": "71 999 88 77", "email": "", "termin_platnosci_dni": "7"},
            ).status_code,
            302,
        )
        self.assertEqual(
            self.query_one("SELECT email, termin_platnosci_dni FROM dostawcy WHERE id = :id", {"id": dost_id}),
            (None, 7),
        )

        for cl in (mechanik, doradca, klient):
            self.assertEqual(
                cl.post(
                    "/logistyka/dostawcy/dodaj",
                    data={"nazwa": "Nieuprawniony", "nip": "1112223344", "telefon": "500 500 500"},
                ).status_code,
                403,
            )
            self.assertEqual(
                cl.post(
                    "/logistyka/dostawcy/1/edytuj",
                    data={"nazwa": "Nieuprawniony", "nip": "1112223344", "telefon": "500 500 500"},
                ).status_code,
                403,
            )

    def test_pipeline_8_aktywacja_konta_telefonem_i_dwuetapowe_logowanie(self) -> None:
        """Jednoetapowy formularz (1 okienko na raz): aktywacja przez telefon + dowolny kod -> ustawienie loginu/hasła -> logowanie loginem lub telefonem."""
        doradca = self.client_for("doradca")

        # 1) Na /klienci/ nie ma pól login/hasło w formularzu nowego klienta ani + Utwórz konto
        h_klienci = doradca.get("/klienci/").data.decode("utf-8")
        self.assertNotIn('name="login"', h_klienci)
        self.assertNotIn('name="haslo"', h_klienci)
        self.assertNotIn("+ Utwórz konto", h_klienci)
        self.assertIn("Aktywacja numerem tel.", h_klienci)

        # Dodaj klienta samym telefonem
        r_add = doradca.post(
            "/klienci/dodaj",
            data={"imie": "Tomasz", "nazwisko": "Testowy", "telefon": "555 111 222"},
            follow_redirects=True,
        )
        self.assertIn("samodzielnie aktywować konto", r_add.data.decode("utf-8"))
        tomasz_id = self.query_one("SELECT id FROM klienci WHERE nazwisko = 'Testowy'")[0]

        # Duplikat telefonu z innym formatowaniem jest blokowany
        r_dup = doradca.post(
            "/klienci/dodaj",
            data={"imie": "Inny", "nazwisko": "Klient", "telefon": "555-111-222"},
            follow_redirects=True,
        )
        self.assertIn("już istnieje w systemie", r_dup.data.decode("utf-8"))

        # 2) Ekran /login pokazuje WYŁĄCZNIE jedno okienko (identyfikator), bez hasła
        c = self.app.test_client()
        h_step1 = c.get("/login").data.decode("utf-8")
        self.assertIn('name="identyfikator"', h_step1)
        self.assertNotIn('name="haslo"', h_step1)
        self.assertNotIn('name="kod"', h_step1)

        # 3) Pierwsze logowanie numerem (bez spacji: 555111222) -> komunikat o wysłanym kodzie + 1 pole 'kod'
        r_s1 = c.post("/login", data={"krok": "identyfikator", "identyfikator": "555111222"}, follow_redirects=True)
        h_s2 = r_s1.data.decode("utf-8")
        self.assertIn("wysłano kod weryfikacyjny", h_s2)
        self.assertIn('name="kod"', h_s2)
        self.assertNotIn('name="identyfikator"', h_s2)
        self.assertNotIn('name="haslo"', h_s2)

        # Wpisanie dowolnego kodu -> ekran ustawienia loginu i hasła
        r_s2 = c.post("/login", data={"krok": "kod_sms", "kod": "test-kod"}, follow_redirects=True)
        h_s3 = r_s2.data.decode("utf-8")
        self.assertIn('name="nowy_login"', h_s3)
        self.assertIn('name="nowe_haslo"', h_s3)

        # Zajęty login zostaje odrzucony
        r_busy = c.post(
            "/login",
            data={"krok": "ustaw_konto", "nowy_login": "klient", "nowe_haslo": "mojeHaslo1"},
            follow_redirects=True,
        )
        self.assertIn("już zajęty", r_busy.data.decode("utf-8"))

        # Wolny login -> tworzy konto i od razu loguje
        r_ok = c.post(
            "/login",
            data={"krok": "ustaw_konto", "nowy_login": "tomasz.test", "nowe_haslo": "mojeHaslo1"},
            follow_redirects=False,
        )
        self.assertEqual(r_ok.status_code, 302)
        self.assertEqual(c.get("/").status_code, 200)

        # 4) Wylogowanie -> ponowne logowanie LOGINEM + HASŁEM
        c.post("/logout")
        c_login = self.client_for("tomasz.test", haslo="mojeHaslo1")
        self.assertEqual(c_login.get("/").status_code, 200)

        # 5) Ponowne logowanie NUMEREM TELEFONU + HASŁEM (bez kroku kod_sms!)
        c_tel = self.app.test_client()
        r_t1 = c_tel.post("/login", data={"krok": "identyfikator", "identyfikator": "555-111-222"}, follow_redirects=True)
        h_t2 = r_t1.data.decode("utf-8")
        self.assertIn('name="haslo"', h_t2)
        self.assertNotIn('name="kod"', h_t2)

        # Błędne hasło zostaje na kroku hasło
        r_bad = c_tel.post("/login", data={"krok": "haslo", "haslo": "zle"}, follow_redirects=True)
        self.assertIn("Nieprawidłowe hasło", r_bad.data.decode("utf-8"))
        self.assertIn('name="haslo"', r_bad.data.decode("utf-8"))

        # Poprawne hasło loguje
        r_good = c_tel.post("/login", data={"krok": "haslo", "haslo": "mojeHaslo1"}, follow_redirects=False)
        self.assertEqual(r_good.status_code, 302)
        self.assertEqual(c_tel.get("/").status_code, 200)

        # 6) Zmiana numeru telefonu przez doradcę: stary przestaje działać, nowy działa z tym samym hasłem
        doradca.post(f"/klienci/{tomasz_id}/telefon", data={"telefon": "555 999 888"})
        c_old = self.app.test_client()
        r_old = c_old.post("/login", data={"krok": "identyfikator", "identyfikator": "555 111 222"}, follow_redirects=True)
        self.assertIn("Nie znaleziono konta", r_old.data.decode("utf-8"))
        c_new = self.client_for("555999888", haslo="mojeHaslo1")
        self.assertEqual(c_new.get("/").status_code, 200)
