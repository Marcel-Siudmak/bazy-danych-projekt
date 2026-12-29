-- ============================================================================
-- PROJEKT: SYSTEM ZARZĄDZANIA SIECIĄ SERWISÓW SAMOCHODOWYCH
-- PLIK INICJALIZACYJNY BAZY DANYCH (DDL + INDEKSY + SEED + PL/pgSQL)
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS citext;

-- ============================================================================
-- 1. MODUŁ: STRUKTURA ORGANIZACYJNA I PERSONEL
-- ============================================================================

CREATE TABLE serwisy (
    id BIGSERIAL PRIMARY KEY,
    nazwa VARCHAR(100) NOT NULL,
    miasto VARCHAR(100) NOT NULL,
    adres VARCHAR(150) NOT NULL,
    telefon VARCHAR(20) NOT NULL,
    nip_filii VARCHAR(15) UNIQUE
);

CREATE TABLE stanowiska (
    id BIGSERIAL PRIMARY KEY,
    nazwa VARCHAR(50) NOT NULL,
    opis TEXT
);

CREATE TABLE pracownicy (
    id BIGSERIAL PRIMARY KEY,
    serwis_id BIGINT NOT NULL,
    stanowisko_id BIGINT NOT NULL,
    imie VARCHAR(50) NOT NULL,
    nazwisko VARCHAR(50) NOT NULL,
    telefon VARCHAR(20) NOT NULL,
    email VARCHAR(100) UNIQUE,
    stawka_godzinowa NUMERIC(8, 2) NOT NULL,
    FOREIGN KEY (serwis_id) REFERENCES serwisy(id),
    FOREIGN KEY (stanowisko_id) REFERENCES stanowiska(id)
);

-- ============================================================================
-- 2. MODUŁ: KLIENCI I POJAZDY
-- ============================================================================

CREATE TABLE klienci (
    id BIGSERIAL PRIMARY KEY,
    imie VARCHAR(50),
    nazwisko VARCHAR(50),
    firma_nazwa VARCHAR(100),
    nip VARCHAR(15),
    telefon VARCHAR(20) NOT NULL,
    email VARCHAR(100),
    CHECK (
        (imie IS NOT NULL AND nazwisko IS NOT NULL)
        OR (firma_nazwa IS NOT NULL)
    )
);

CREATE TABLE pojazdy (
    id BIGSERIAL PRIMARY KEY,
    vin VARCHAR(17) UNIQUE NOT NULL,
    nr_rejestracyjny VARCHAR(10) NOT NULL,
    marka VARCHAR(50) NOT NULL,
    model VARCHAR(50) NOT NULL,
    rok_produkcji INT NOT NULL,
    kod_silnika VARCHAR(20),
    pojemnosc_cm3 INT
);

-- ============================================================================
-- 3. MODUŁ: UWIERZYTELNIANIE I KONTA (FLASK-LOGIN & RBAC)
-- ============================================================================

CREATE TABLE uzytkownicy (
    id BIGSERIAL PRIMARY KEY,
    login VARCHAR(100) UNIQUE NOT NULL,
    haslo_hash VARCHAR(255) NOT NULL,
    rola VARCHAR(20) NOT NULL CHECK (rola IN ('klient', 'pracownik', 'admin')),
    klient_id BIGINT UNIQUE,
    pracownik_id BIGINT UNIQUE,
    aktywny BOOLEAN NOT NULL DEFAULT TRUE,
    utworzono_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (klient_id) REFERENCES klienci(id) ON DELETE CASCADE,
    FOREIGN KEY (pracownik_id) REFERENCES pracownicy(id) ON DELETE CASCADE,
    CHECK (
        (rola = 'klient' AND klient_id IS NOT NULL AND pracownik_id IS NULL) OR
        (rola = 'pracownik' AND pracownik_id IS NOT NULL AND klient_id IS NULL) OR
        (rola = 'admin')
    )
);

-- ============================================================================
-- 4. MODUŁ: KATALOG USŁUG I ZLECENIA WARSZTATOWE
-- ============================================================================

CREATE TABLE uslugi_katalog (
    id BIGSERIAL PRIMARY KEY,
    nazwa VARCHAR(100) NOT NULL,
    cena_bazowa_robocizny NUMERIC(8, 2) NOT NULL,
    domyslny_czas_rbg NUMERIC(4, 2)
);

CREATE TABLE zlecenia (
    id BIGSERIAL PRIMARY KEY,
    pojazd_id BIGINT NOT NULL,
    klient_id BIGINT NOT NULL,
    serwis_id BIGINT NOT NULL,
    doradca_id BIGINT NOT NULL,
    data_przyjecia TIMESTAMP NOT NULL DEFAULT clock_timestamp(),
    data_zakonczenia TIMESTAMP,
    przebieg_przy_przyjeciu INT NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'przyjete'
        CHECK (status IN ('przyjete', 'do_akceptacji', 'w_trakcie', 'oczekuje_na_czesci', 'gotowe', 'wydane', 'anulowane')),
    kosztorys_zatwierdzony BOOLEAN NOT NULL DEFAULT FALSE,
    opis_usterki TEXT,
    FOREIGN KEY (pojazd_id) REFERENCES pojazdy(id),
    FOREIGN KEY (klient_id) REFERENCES klienci(id),
    FOREIGN KEY (serwis_id) REFERENCES serwisy(id),
    FOREIGN KEY (doradca_id) REFERENCES pracownicy(id)
);

CREATE TABLE zlecenia_pozycje_uslug (
    id BIGSERIAL PRIMARY KEY,
    zlecenie_id BIGINT NOT NULL,
    usluga_id BIGINT NOT NULL,
    mechanik_id BIGINT,
    zastosowana_cena_robocizny NUMERIC(8, 2) NOT NULL,
    planowane_rbg NUMERIC(4, 2) NOT NULL DEFAULT 1.00 CHECK (planowane_rbg > 0),
    przepracowane_rbg NUMERIC(4, 2) NOT NULL DEFAULT 0.00 CHECK (przepracowane_rbg >= 0),
    wykonana BOOLEAN NOT NULL DEFAULT FALSE,
    zatwierdzona BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (zlecenie_id) REFERENCES zlecenia(id) ON DELETE CASCADE,
    FOREIGN KEY (usluga_id) REFERENCES uslugi_katalog(id),
    FOREIGN KEY (mechanik_id) REFERENCES pracownicy(id)
);

-- ============================================================================
-- 5. MODUŁ: KATALOG CZĘŚCI, MAGAZYN I DOSTAWCY
-- ============================================================================

CREATE TABLE kategorie_czesci (
    id BIGSERIAL PRIMARY KEY,
    nazwa VARCHAR(50) NOT NULL
);

CREATE TABLE czesci (
    id BIGSERIAL PRIMARY KEY,
    kategoria_id BIGINT NOT NULL,
    kod_producenta VARCHAR(50) NOT NULL,
    kod_oem VARCHAR(50),
    nazwa VARCHAR(100) NOT NULL,
    jednostka_miary VARCHAR(10) DEFAULT 'szt',
    cena_sprzedazy_brutto NUMERIC(8, 2) NOT NULL,
    FOREIGN KEY (kategoria_id) REFERENCES kategorie_czesci(id)
);

CREATE TABLE magazyn_stany (
    serwis_id BIGINT NOT NULL,
    czesc_id BIGINT NOT NULL,
    ilosc NUMERIC(10, 3) NOT NULL DEFAULT 0,
    stan_minimalny NUMERIC(10, 3) NOT NULL DEFAULT 0,
    PRIMARY KEY (serwis_id, czesc_id),
    FOREIGN KEY (serwis_id) REFERENCES serwisy(id),
    FOREIGN KEY (czesc_id) REFERENCES czesci(id)
);

CREATE TABLE zlecenia_uzyte_czesci (
    id BIGSERIAL PRIMARY KEY,
    zlecenie_id BIGINT NOT NULL,
    czesc_id BIGINT NOT NULL,
    ilosc NUMERIC(10, 3) NOT NULL,
    cena_sprzedazy_jednostkowa NUMERIC(8, 2) NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'planowana'
        CHECK (status IN ('planowana', 'zamowiona_mm', 'zamowiona_dostawa', 'pobrana')),
    zatwierdzona BOOLEAN NOT NULL DEFAULT FALSE,
    przesuniecie_id BIGINT,
    dostawa_id BIGINT,
    FOREIGN KEY (zlecenie_id) REFERENCES zlecenia(id) ON DELETE CASCADE,
    FOREIGN KEY (czesc_id) REFERENCES czesci(id)
);

CREATE TABLE dostawcy (
    id BIGSERIAL PRIMARY KEY,
    nazwa VARCHAR(100) NOT NULL,
    nip VARCHAR(15) UNIQUE NOT NULL,
    telefon VARCHAR(20) NOT NULL,
    email VARCHAR(100),
    termin_platnosci_dni INT DEFAULT 14
);

CREATE TABLE czesci_kompatybilnosc (
    id BIGSERIAL PRIMARY KEY,
    czesc_id BIGINT NOT NULL,
    marka VARCHAR(50) NOT NULL,
    model VARCHAR(50) NOT NULL,
    rok_od INT,
    rok_do INT,
    kod_silnika VARCHAR(20),
    pojemnosc_cm3 INT,
    FOREIGN KEY (czesc_id) REFERENCES czesci(id) ON DELETE CASCADE,
    CHECK (rok_od IS NULL OR rok_do IS NULL OR rok_od <= rok_do)
);

CREATE TABLE czesci_dostawcy (
    czesc_id BIGINT NOT NULL,
    dostawca_id BIGINT NOT NULL,
    cena_zakupu_netto NUMERIC(8, 2) NOT NULL CHECK (cena_zakupu_netto >= 0),
    czas_dostawy_dni INT NOT NULL DEFAULT 2 CHECK (czas_dostawy_dni >= 0),
    PRIMARY KEY (czesc_id, dostawca_id),
    FOREIGN KEY (czesc_id) REFERENCES czesci(id) ON DELETE CASCADE,
    FOREIGN KEY (dostawca_id) REFERENCES dostawcy(id) ON DELETE CASCADE
);

CREATE TABLE dostawy (
    id BIGSERIAL PRIMARY KEY,
    dostawca_id BIGINT NOT NULL,
    serwis_id BIGINT NOT NULL,
    nr_faktury_dostawcy VARCHAR(50),
    data_zamowienia TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    data_przyjecia TIMESTAMP,
    status VARCHAR(30) NOT NULL DEFAULT 'zamowione'
        CHECK (status IN ('zamowione', 'w_transporcie', 'przyjete_czesciowo', 'przyjete_calkowicie', 'anulowane')),
    FOREIGN KEY (dostawca_id) REFERENCES dostawcy(id),
    FOREIGN KEY (serwis_id) REFERENCES serwisy(id)
);

CREATE TABLE dostawy_pozycje (
    id BIGSERIAL PRIMARY KEY,
    dostawa_id BIGINT NOT NULL,
    czesc_id BIGINT NOT NULL,
    ilosc_zamowiona NUMERIC(10, 3) NOT NULL,
    ilosc_przyjeta NUMERIC(10, 3) NOT NULL DEFAULT 0,
    cena_zakupu_netto NUMERIC(8, 2) NOT NULL,
    FOREIGN KEY (dostawa_id) REFERENCES dostawy(id) ON DELETE CASCADE,
    FOREIGN KEY (czesc_id) REFERENCES czesci(id)
);

-- ============================================================================
-- 6. MODUŁ: PRZESUNIĘCIA MIĘDZYMAGAZYNOWE (MM)
-- ============================================================================

CREATE TABLE przesuniecia_magazynowe (
    id BIGSERIAL PRIMARY KEY,
    serwis_zrodlowy_id BIGINT NOT NULL,
    serwis_docelowy_id BIGINT NOT NULL,
    pracownik_wydajacy_id BIGINT NOT NULL,
    pracownik_odbierajacy_id BIGINT,
    data_wyslania TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    data_odebrania TIMESTAMP,
    status VARCHAR(30) NOT NULL DEFAULT 'w_drodze'
        CHECK (status IN ('w_drodze', 'odebrane', 'odrzucone')),
    FOREIGN KEY (serwis_zrodlowy_id) REFERENCES serwisy(id),
    FOREIGN KEY (serwis_docelowy_id) REFERENCES serwisy(id),
    FOREIGN KEY (pracownik_wydajacy_id) REFERENCES pracownicy(id),
    FOREIGN KEY (pracownik_odbierajacy_id) REFERENCES pracownicy(id),
    CHECK (serwis_zrodlowy_id <> serwis_docelowy_id)
);

CREATE TABLE przesuniecia_magazynowe_pozycje (
    id BIGSERIAL PRIMARY KEY,
    przesuniecie_id BIGINT NOT NULL,
    czesc_id BIGINT NOT NULL,
    ilosc NUMERIC(10, 3) NOT NULL,
    FOREIGN KEY (przesuniecie_id) REFERENCES przesuniecia_magazynowe(id) ON DELETE CASCADE,
    FOREIGN KEY (czesc_id) REFERENCES czesci(id)
);

-- Klucze obce zlecenia_uzyte_czesci -> przesuniecia_magazynowe / dostawy
ALTER TABLE zlecenia_uzyte_czesci
    ADD CONSTRAINT fk_uzyte_czesci_przesuniecie
    FOREIGN KEY (przesuniecie_id) REFERENCES przesuniecia_magazynowe(id) ON DELETE SET NULL;

ALTER TABLE zlecenia_uzyte_czesci
    ADD CONSTRAINT fk_uzyte_czesci_dostawa
    FOREIGN KEY (dostawa_id) REFERENCES dostawy(id) ON DELETE SET NULL;

-- ============================================================================
-- 7. INDEKSY DLA KLUCZY OBCYCH (OPTYMALIZACJA ZAPYTAŃ JOIN)
-- ============================================================================

CREATE INDEX idx_pracownicy_serwis ON pracownicy(serwis_id);
CREATE INDEX idx_pracownicy_stanowisko ON pracownicy(stanowisko_id);
CREATE UNIQUE INDEX uq_klienci_telefon_norm
    ON klienci (regexp_replace(telefon, '[^0-9]', '', 'g'));
CREATE INDEX idx_uzytkownicy_klient ON uzytkownicy(klient_id);
CREATE INDEX idx_uzytkownicy_pracownik ON uzytkownicy(pracownik_id);
CREATE INDEX idx_zlecenia_pojazd ON zlecenia(pojazd_id);
CREATE INDEX idx_zlecenia_klient ON zlecenia(klient_id);
CREATE INDEX idx_zlecenia_serwis ON zlecenia(serwis_id);
CREATE INDEX idx_zlecenia_doradca ON zlecenia(doradca_id);
CREATE INDEX idx_zlecenia_status ON zlecenia(status);
CREATE INDEX idx_pozycje_uslug_zlecenie ON zlecenia_pozycje_uslug(zlecenie_id);
CREATE INDEX idx_pozycje_uslug_usluga ON zlecenia_pozycje_uslug(usluga_id);
CREATE INDEX idx_pozycje_uslug_mechanik ON zlecenia_pozycje_uslug(mechanik_id);
CREATE INDEX idx_czesci_kategoria ON czesci(kategoria_id);
CREATE INDEX idx_magazyn_stany_czesc ON magazyn_stany(czesc_id);
CREATE INDEX idx_uzyte_czesci_zlecenie ON zlecenia_uzyte_czesci(zlecenie_id);
CREATE INDEX idx_uzyte_czesci_czesc ON zlecenia_uzyte_czesci(czesc_id);
CREATE INDEX idx_uzyte_czesci_przesuniecie ON zlecenia_uzyte_czesci(przesuniecie_id);
CREATE INDEX idx_uzyte_czesci_dostawa ON zlecenia_uzyte_czesci(dostawa_id);
CREATE INDEX idx_dostawy_dostawca ON dostawy(dostawca_id);
CREATE INDEX idx_dostawy_serwis ON dostawy(serwis_id);
CREATE INDEX idx_dostawy_pozycje_dostawa ON dostawy_pozycje(dostawa_id);
CREATE INDEX idx_dostawy_pozycje_czesc ON dostawy_pozycje(czesc_id);
CREATE INDEX idx_przesuniecia_zrodlo ON przesuniecia_magazynowe(serwis_zrodlowy_id);
CREATE INDEX idx_przesuniecia_cel ON przesuniecia_magazynowe(serwis_docelowy_id);
CREATE INDEX idx_przesuniecia_pozycje_przesuniecie ON przesuniecia_magazynowe_pozycje(przesuniecie_id);
CREATE INDEX idx_przesuniecia_pozycje_czesc ON przesuniecia_magazynowe_pozycje(czesc_id);
CREATE INDEX idx_kompatybilnosc_czesc ON czesci_kompatybilnosc(czesc_id);
CREATE INDEX idx_kompatybilnosc_marka_model ON czesci_kompatybilnosc(LOWER(marka), LOWER(model));
CREATE INDEX idx_czesci_dostawcy_dostawca ON czesci_dostawcy(dostawca_id);

-- ============================================================================
-- 8. DANE POCZĄTKOWE (SEED DATA - ŚRODOWISKO TESTOWE)
-- ============================================================================

-- 8.1. Placówki serwisowe
INSERT INTO serwisy (id, nazwa, miasto, adres, telefon, nip_filii) VALUES
(1, 'Serwis Centralny - Hub', 'Wrocław', 'ul. Krakowska 100', '71 300 10 20', '8970010011'),
(2, 'Filia Południe', 'Wrocław', 'ul. Borowska 250', '71 300 20 30', '8970010022');
ALTER SEQUENCE serwisy_id_seq RESTART WITH 3;

-- 8.2. Stanowiska
INSERT INTO stanowiska (id, nazwa, opis) VALUES
(1, 'Administrator Systemu', 'Uprawnienia nadrzędne techniczne'),
(2, 'Kierownik Serwisu', 'Zarządzanie filią, personelem, magazynem i marżami'),
(3, 'Doradca Serwisowy', 'Obsługa klienta, wycena, otwieranie i zamykanie zleceń'),
(4, 'Mechanik / Diagnosta', 'Wykonywanie napraw warsztatowych, wpisywanie RBG'),
(5, 'Magazynier / Logistyk', 'Monitorowanie zamówień zewnętrznych i przesunięć MM, podgląd dostawców, potwierdzanie odbioru dostaw i przesunięć');
ALTER SEQUENCE stanowiska_id_seq RESTART WITH 6;

-- 8.3. Pracownicy
INSERT INTO pracownicy (id, serwis_id, stanowisko_id, imie, nazwisko, telefon, email, stawka_godzinowa) VALUES
(1, 1, 2, 'Tomasz', 'Zarządca', '601 111 222', 'kierownik@serwis.pl', 75.00),
(2, 1, 3, 'Kamil', 'Doradzki', '602 222 333', 'doradca@serwis.pl', 55.00),
(3, 1, 4, 'Paweł', 'Klucz', '603 333 444', 'mechanik@serwis.pl', 48.00),
(4, 2, 2, 'Anna', 'Filiańska', '604 444 555', 'kierownik2@serwis.pl', 72.00),
(5, 2, 4, 'Piotr', 'Warsztatowy', '605 555 666', 'mechanik2@serwis.pl', 46.00),
(6, 1, 5, 'Marek', 'Magazynowy', '606 666 777', 'magazynier@serwis.pl', 45.00),
(7, 2, 5, 'Katarzyna', 'Logistyczna', '607 777 888', 'magazynier2@serwis.pl', 45.00);
ALTER SEQUENCE pracownicy_id_seq RESTART WITH 8;

-- 8.4. Klienci (klient 3 to firma bez imienia i nazwiska)
INSERT INTO klienci (id, imie, nazwisko, firma_nazwa, nip, telefon, email) VALUES
(1, 'Jan', 'Kowalski', NULL, NULL, '501 999 888', 'jan.kowalski@gmail.com'),
(2, 'Marek', 'Nowak', 'Nowak Transport Sp. z o.o.', '8981234567', '502 777 666', 'biuro@nowaktransport.pl'),
(3, NULL, NULL, 'Auto-Flota Wrocław Sp. z o.o.', '8992223344', '71 400 50 60', 'flota@autoflota.pl');
ALTER SEQUENCE klienci_id_seq RESTART WITH 4;

-- 8.5. Pojazdy (identyfikowane po VIN; powiązanie z klientami wynika naturalnie ze zleceń)
INSERT INTO pojazdy (id, vin, nr_rejestracyjny, marka, model, rok_produkcji, kod_silnika, pojemnosc_cm3) VALUES
(1, 'WAUZZZ8E12A098765', 'DW 1234A', 'Audi', 'A4 B6', 2002, 'ALT', 1984),
(2, 'WVWZZZ3CZ8E112233', 'DW 9988X', 'Volkswagen', 'Passat B6', 2008, 'BMP', 1968),
(3, 'TMBJJ7NE1M0123456', 'DW 7744K', 'Skoda', 'Octavia', 2021, 'DPCA', 1498);
ALTER SEQUENCE pojazdy_id_seq RESTART WITH 4;

-- 8.6. Użytkownicy do logowania we Flask-Login (hasło testowe dla wszystkich kont: haslo123)
INSERT INTO uzytkownicy (id, login, haslo_hash, rola, klient_id, pracownik_id, aktywny) VALUES
(1, 'admin', 'scrypt:32768:8:1$XuGLi19Ysw9RFOdU$84d57ea0502cb37a40d4ac0de11c765c3bcca1839495c80ab0f2ecbde7c4db9a73097d9cf9107589bdf9840c7a43ec47be433ca060215728e9fed072be9f495a', 'admin', NULL, NULL, TRUE),
(2, 'kierownik', 'scrypt:32768:8:1$XuGLi19Ysw9RFOdU$84d57ea0502cb37a40d4ac0de11c765c3bcca1839495c80ab0f2ecbde7c4db9a73097d9cf9107589bdf9840c7a43ec47be433ca060215728e9fed072be9f495a', 'pracownik', NULL, 1, TRUE),
(3, 'doradca', 'scrypt:32768:8:1$XuGLi19Ysw9RFOdU$84d57ea0502cb37a40d4ac0de11c765c3bcca1839495c80ab0f2ecbde7c4db9a73097d9cf9107589bdf9840c7a43ec47be433ca060215728e9fed072be9f495a', 'pracownik', NULL, 2, TRUE),
(4, 'mechanik', 'scrypt:32768:8:1$XuGLi19Ysw9RFOdU$84d57ea0502cb37a40d4ac0de11c765c3bcca1839495c80ab0f2ecbde7c4db9a73097d9cf9107589bdf9840c7a43ec47be433ca060215728e9fed072be9f495a', 'pracownik', NULL, 3, TRUE),
(5, 'klient', 'scrypt:32768:8:1$XuGLi19Ysw9RFOdU$84d57ea0502cb37a40d4ac0de11c765c3bcca1839495c80ab0f2ecbde7c4db9a73097d9cf9107589bdf9840c7a43ec47be433ca060215728e9fed072be9f495a', 'klient', 1, NULL, TRUE),
(6, 'kierownik2', 'scrypt:32768:8:1$XuGLi19Ysw9RFOdU$84d57ea0502cb37a40d4ac0de11c765c3bcca1839495c80ab0f2ecbde7c4db9a73097d9cf9107589bdf9840c7a43ec47be433ca060215728e9fed072be9f495a', 'pracownik', NULL, 4, TRUE),
(7, 'mechanik2', 'scrypt:32768:8:1$XuGLi19Ysw9RFOdU$84d57ea0502cb37a40d4ac0de11c765c3bcca1839495c80ab0f2ecbde7c4db9a73097d9cf9107589bdf9840c7a43ec47be433ca060215728e9fed072be9f495a', 'pracownik', NULL, 5, TRUE),
(8, 'klient2', 'scrypt:32768:8:1$XuGLi19Ysw9RFOdU$84d57ea0502cb37a40d4ac0de11c765c3bcca1839495c80ab0f2ecbde7c4db9a73097d9cf9107589bdf9840c7a43ec47be433ca060215728e9fed072be9f495a', 'klient', 2, NULL, TRUE),
(9, 'magazynier', 'scrypt:32768:8:1$XuGLi19Ysw9RFOdU$84d57ea0502cb37a40d4ac0de11c765c3bcca1839495c80ab0f2ecbde7c4db9a73097d9cf9107589bdf9840c7a43ec47be433ca060215728e9fed072be9f495a', 'pracownik', NULL, 6, TRUE),
(10, 'magazynier2', 'scrypt:32768:8:1$XuGLi19Ysw9RFOdU$84d57ea0502cb37a40d4ac0de11c765c3bcca1839495c80ab0f2ecbde7c4db9a73097d9cf9107589bdf9840c7a43ec47be433ca060215728e9fed072be9f495a', 'pracownik', NULL, 7, TRUE);
ALTER SEQUENCE uzytkownicy_id_seq RESTART WITH 11;

-- 8.7. Katalog usług
INSERT INTO uslugi_katalog (id, nazwa, cena_bazowa_robocizny, domyslny_czas_rbg) VALUES
(1, 'Wymiana oleju silnikowego i filtra oleju', 120.00, 0.75),
(2, 'Wymiana tarcz i klocków hamulcowych (oś przednia)', 200.00, 1.50),
(3, 'Komputerowa diagnostyka układu wtryskowego i zapłonu', 150.00, 1.00),
(4, 'Serwis układu klimatyzacji z odgrzybianiem', 180.00, 1.00);
ALTER SEQUENCE uslugi_katalog_id_seq RESTART WITH 5;

-- 8.8. Kategorie części i kartoteka towarowa
-- Część nr 4 celowo nie ma stanu w żadnej filii (do testów automatycznego zamówienia zewnętrznego)
INSERT INTO kategorie_czesci (id, nazwa) VALUES
(1, 'Filtry'),
(2, 'Układ hamulcowy'),
(3, 'Płyny i oleje eksploatacyjne');
ALTER SEQUENCE kategorie_czesci_id_seq RESTART WITH 4;

INSERT INTO czesci (id, kategoria_id, kod_producenta, kod_oem, nazwa, jednostka_miary, cena_sprzedazy_brutto) VALUES
(1, 1, 'HU 719/7 x', '06D 115 562', 'Filtr oleju MANN-FILTER', 'szt', 45.00),
(2, 2, 'P 85 020', '8E0 698 151 J', 'Klocki hamulcowe przednie Brembo', 'kpl', 185.00),
(3, 3, 'EDGE 5W-40 4L', NULL, 'Olej silnikowy Castrol EDGE Titanium 5W-40 4L', 'szt', 160.00),
(4, 2, '24.0125-0158.1', '8E0 615 301 Q', 'Tarcze hamulcowe przednie ATE', 'kpl', 420.00),
(5, 1, 'W 712/95', '04E 115 561 H', 'Filtr oleju MANN-FILTER 1.5 TSI', 'szt', 52.00);
ALTER SEQUENCE czesci_id_seq RESTART WITH 6;

-- 8.9. Stany magazynowe w filiach
INSERT INTO magazyn_stany (serwis_id, czesc_id, ilosc, stan_minimalny) VALUES
(1, 1, 15.000, 3.000),
(1, 2, 8.000, 2.000),
(1, 3, 20.000, 5.000),
(1, 5, 6.000, 2.000),
(2, 1, 4.000, 2.000),
(2, 2, 0.000, 2.000),
(2, 3, 1.000, 3.000);

-- 8.10. Dostawcy
INSERT INTO dostawcy (id, nazwa, nip, telefon, email, termin_platnosci_dni) VALUES
(1, 'Inter Cars S.A. Filia Wrocław', '1181452946', '71 780 00 00', 'wroclaw@intercars.eu', 30),
(2, 'Auto Partner S.A.', '6342721865', '71 390 00 00', 'sprzedaz@autopartner.com', 14);
ALTER SEQUENCE dostawcy_id_seq RESTART WITH 3;

-- 8.11. Przykładowe zlecenia
-- #1: gotowy kosztorys czekający na akceptację konta 'klient' (Jan Kowalski)
-- #2: zakończone i wydane zlecenie w Serwisie Centralnym (dane przychodowe)
-- #3: kosztorys czekający na akceptację klienta w Filii Południe (brak klocków -> automatyczne MM przy akceptacji!)
INSERT INTO zlecenia (id, pojazd_id, klient_id, serwis_id, doradca_id, data_przyjecia, data_zakonczenia, przebieg_przy_przyjeciu, status, kosztorys_zatwierdzony, opis_usterki) VALUES
(1, 1, 1, 1, 2, CURRENT_TIMESTAMP - INTERVAL '2 days', NULL, 215400, 'do_akceptacji', FALSE, 'Okresowa wymiana oleju, kontrola bicia na kierownicy przy hamowaniu'),
(2, 2, 2, 1, 2, CURRENT_TIMESTAMP - INTERVAL '5 days', CURRENT_TIMESTAMP - INTERVAL '4 days', 284100, 'wydane', TRUE, 'Wymiana przednich klocków hamulcowych'),
(3, 2, 2, 2, 4, CURRENT_TIMESTAMP - INTERVAL '1 day', NULL, 284950, 'do_akceptacji', FALSE, 'Wymiana klocków hamulcowych przednich — Filia Południe');
ALTER SEQUENCE zlecenia_id_seq RESTART WITH 4;

INSERT INTO zlecenia_pozycje_uslug (zlecenie_id, usluga_id, mechanik_id, zastosowana_cena_robocizny, planowane_rbg, przepracowane_rbg, wykonana, zatwierdzona) VALUES
(1, 1, 3, 120.00, 0.75, 0.00, FALSE, FALSE),
(1, 3, 3, 150.00, 1.00, 0.00, FALSE, FALSE),
(2, 2, 3, 200.00, 1.50, 1.50, TRUE, TRUE),
(3, 2, 5, 200.00, 1.50, 0.00, FALSE, FALSE);

INSERT INTO zlecenia_uzyte_czesci (zlecenie_id, czesc_id, ilosc, cena_sprzedazy_jednostkowa, status, zatwierdzona) VALUES
(1, 1, 1.000, 45.00, 'planowana', FALSE),
(1, 3, 1.000, 160.00, 'planowana', FALSE),
(2, 2, 1.000, 185.00, 'pobrana', TRUE),
(3, 2, 1.000, 185.00, 'planowana', FALSE);

-- 8.12. Przykładowa oczekująca dostawa od hurtowni do Filii Południe
INSERT INTO dostawy (id, dostawca_id, serwis_id, nr_faktury_dostawcy, data_zamowienia, status) VALUES
(1, 1, 2, 'FV/IC/2026/001', CURRENT_TIMESTAMP - INTERVAL '1 day', 'zamowione');
ALTER SEQUENCE dostawy_id_seq RESTART WITH 2;

INSERT INTO dostawy_pozycje (dostawa_id, czesc_id, ilosc_zamowiona, ilosc_przyjeta, cena_zakupu_netto) VALUES
(1, 3, 10.000, 0.000, 110.00),
(1, 1, 5.000, 0.000, 28.00);

-- 8.13. Kompatybilność części z pojazdami (wersja silnikowa, lata produkcji)
INSERT INTO czesci_kompatybilnosc (czesc_id, marka, model, rok_od, rok_do, kod_silnika, pojemnosc_cm3) VALUES
(1, 'Audi', 'A4 B6', 2001, 2005, 'ALT', 1984),
(1, 'Volkswagen', 'Passat B6', 2005, 2010, 'BMP', 1968),
(2, 'Audi', 'A4 B6', 2001, 2005, 'ALT', 1984),
(2, 'Volkswagen', 'Passat B6', 2005, 2010, 'BMP', 1968),
(3, 'Audi', 'A4 B6', 2001, 2005, 'ALT', 1984),
(3, 'Volkswagen', 'Passat B6', 2005, 2010, 'BMP', 1968),
(3, 'Skoda', 'Octavia', 2019, 2024, 'DPCA', 1498),
(4, 'Audi', 'A4 B6', 2001, 2005, 'ALT', 1984),
(4, 'Volkswagen', 'Passat B6', 2005, 2010, 'BMP', 1968),
(5, 'Skoda', 'Octavia', 2019, 2024, 'DPCA', 1498);

-- 8.14. Dostawcy przypisani do części (cena zakupu netto i czas dostawy)
INSERT INTO czesci_dostawcy (czesc_id, dostawca_id, cena_zakupu_netto, czas_dostawy_dni) VALUES
(1, 1, 28.00, 1),
(1, 2, 29.50, 2),
(2, 1, 125.00, 1),
(2, 2, 129.00, 2),
(3, 1, 110.00, 1),
(4, 1, 295.00, 2),
(4, 2, 285.00, 1),
(5, 2, 34.00, 1);

-- ============================================================================
-- 9. OBIEKTY PROGRAMOWALNE: WIDOKI, WYZWALACZE, PROCEDURY I FUNKCJE
-- ============================================================================

-- 9.0. Funkcja dopasowująca części kompatybilne z konkretnym pojazdem (marka, model, rocznik, silnik)
CREATE OR REPLACE FUNCTION fn_czesci_kompatybilne_z_pojazdem(p_pojazd_id BIGINT)
RETURNS TABLE (czesc_id BIGINT)
LANGUAGE sql
STABLE
AS $$
    SELECT DISTINCT ck.czesc_id
      FROM czesci_kompatybilnosc ck
      JOIN pojazdy p ON p.id = p_pojazd_id
     WHERE (ck.marka = '*' OR LOWER(ck.marka) = LOWER(p.marka))
       AND (ck.model = '*' OR LOWER(ck.model) = LOWER(p.model))
       AND (ck.rok_od IS NULL OR p.rok_produkcji >= ck.rok_od)
       AND (ck.rok_do IS NULL OR p.rok_produkcji <= ck.rok_do)
       AND (ck.kod_silnika IS NULL OR LOWER(ck.kod_silnika) = LOWER(COALESCE(p.kod_silnika, '')))
       AND (ck.pojemnosc_cm3 IS NULL OR ck.pojemnosc_cm3 = p.pojemnosc_cm3);
$$;

-- 9.1. Widok podsumowujący zlecenia, koszty i postęp prac
CREATE OR REPLACE VIEW v_podsumowanie_zlecen AS
SELECT
    z.id AS zlecenie_id,
    z.serwis_id,
    s.nazwa AS serwis_nazwa,
    z.klient_id,
    COALESCE(
        NULLIF(TRIM(COALESCE(k.imie, '') || ' ' || COALESCE(k.nazwisko, '')), ''),
        k.firma_nazwa
    ) AS klient_nazwa,
    k.firma_nazwa,
    z.pojazd_id,
    (p.marka || ' ' || p.model) AS pojazd_nazwa,
    p.nr_rejestracyjny,
    p.vin,
    z.doradca_id,
    (pr.imie || ' ' || pr.nazwisko) AS doradca_nazwa,
    z.data_przyjecia,
    z.data_zakonczenia,
    z.przebieg_przy_przyjeciu,
    z.status,
    z.kosztorys_zatwierdzony,
    z.opis_usterki,
    COALESCE(u.koszt_robocizny, 0.00)::NUMERIC(12, 2) AS koszt_robocizny,
    COALESCE(u.planowane_rbg, 0.00)::NUMERIC(8, 2) AS planowane_rbg,
    COALESCE(u.suma_rbg, 0.00)::NUMERIC(8, 2) AS suma_rbg,
    COALESCE(u.uslugi_razem, 0) AS uslugi_razem,
    COALESCE(u.uslugi_wykonane, 0) AS uslugi_wykonane,
    COALESCE(u.uslugi_niezatwierdzone, 0) AS uslugi_niezatwierdzone,
    COALESCE(c.koszt_czesci, 0.00)::NUMERIC(12, 2) AS koszt_czesci,
    COALESCE(c.czesci_razem, 0) AS czesci_razem,
    COALESCE(c.czesci_pobrane, 0) AS czesci_pobrane,
    COALESCE(c.czesci_zamowione, 0) AS czesci_zamowione,
    COALESCE(c.czesci_niezatwierdzone, 0) AS czesci_niezatwierdzone,
    (COALESCE(u.koszt_robocizny_zatw, 0.00) + COALESCE(c.koszt_czesci_zatw, 0.00))::NUMERIC(12, 2) AS koszt_zatwierdzony,
    (COALESCE(u.koszt_robocizny_dod, 0.00) + COALESCE(c.koszt_czesci_dod, 0.00))::NUMERIC(12, 2) AS koszt_dodatkowy,
    (COALESCE(u.koszt_robocizny, 0.00) + COALESCE(c.koszt_czesci, 0.00))::NUMERIC(12, 2) AS koszt_calkowity
FROM zlecenia z
JOIN serwisy s ON s.id = z.serwis_id
JOIN klienci k ON k.id = z.klient_id
JOIN pojazdy p ON p.id = z.pojazd_id
JOIN pracownicy pr ON pr.id = z.doradca_id
LEFT JOIN (
    SELECT
        zlecenie_id,
        SUM(zastosowana_cena_robocizny) AS koszt_robocizny,
        COALESCE(SUM(zastosowana_cena_robocizny) FILTER (WHERE zatwierdzona), 0.00) AS koszt_robocizny_zatw,
        COALESCE(SUM(zastosowana_cena_robocizny) FILTER (WHERE NOT zatwierdzona), 0.00) AS koszt_robocizny_dod,
        SUM(planowane_rbg) AS planowane_rbg,
        SUM(przepracowane_rbg) AS suma_rbg,
        COUNT(*) AS uslugi_razem,
        COUNT(*) FILTER (WHERE wykonana) AS uslugi_wykonane,
        COUNT(*) FILTER (WHERE NOT zatwierdzona) AS uslugi_niezatwierdzone
    FROM zlecenia_pozycje_uslug
    GROUP BY zlecenie_id
) u ON u.zlecenie_id = z.id
LEFT JOIN (
    SELECT
        zlecenie_id,
        SUM(ilosc * cena_sprzedazy_jednostkowa) AS koszt_czesci,
        COALESCE(SUM(ilosc * cena_sprzedazy_jednostkowa) FILTER (WHERE zatwierdzona), 0.00) AS koszt_czesci_zatw,
        COALESCE(SUM(ilosc * cena_sprzedazy_jednostkowa) FILTER (WHERE NOT zatwierdzona), 0.00) AS koszt_czesci_dod,
        COUNT(*) AS czesci_razem,
        COUNT(*) FILTER (WHERE status = 'pobrana') AS czesci_pobrane,
        COUNT(*) FILTER (WHERE status IN ('zamowiona_mm', 'zamowiona_dostawa')) AS czesci_zamowione,
        COUNT(*) FILTER (WHERE NOT zatwierdzona) AS czesci_niezatwierdzone
    FROM zlecenia_uzyte_czesci
    GROUP BY zlecenie_id
) c ON c.zlecenie_id = z.id;

-- 9.2. Widok alertów magazynowych (stany poniżej minimum w poszczególnych filiach)
CREATE OR REPLACE VIEW v_alerty_magazynowe AS
SELECT
    ms.serwis_id,
    s.nazwa AS serwis_nazwa,
    ms.czesc_id,
    cz.kod_producenta,
    cz.nazwa AS czesc_nazwa,
    cz.jednostka_miary,
    ms.ilosc,
    ms.stan_minimalny,
    (ms.stan_minimalny - ms.ilosc)::NUMERIC(10, 3) AS brakujaca_ilosc
FROM magazyn_stany ms
JOIN serwisy s ON s.id = ms.serwis_id
JOIN czesci cz ON cz.id = ms.czesc_id
WHERE ms.ilosc < ms.stan_minimalny
ORDER BY (ms.stan_minimalny - ms.ilosc) DESC, s.id, cz.nazwa;

-- 9.3. Automatyczne przeliczanie statusu zlecenia na podstawie stanu usług i części
CREATE OR REPLACE FUNCTION fn_przelicz_status_zlecenia(p_zlecenie_id BIGINT)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_status VARCHAR(30);
    v_zatwierdzony BOOLEAN;
    v_uslugi_all INT;
    v_uslugi_niewykonane INT;
    v_uslugi_niezatw INT;
    v_czesci_all INT;
    v_czesci_zamowione INT;
    v_czesci_niepobrane INT;
    v_czesci_niezatw INT;
    v_nowy_status VARCHAR(30);
BEGIN
    SELECT status, kosztorys_zatwierdzony
      INTO v_status, v_zatwierdzony
      FROM zlecenia
     WHERE id = p_zlecenie_id;

    IF NOT FOUND OR v_status IN ('wydane', 'anulowane') THEN
        RETURN;
    END IF;

    SELECT
        COUNT(*),
        COUNT(*) FILTER (WHERE NOT wykonana),
        COUNT(*) FILTER (WHERE NOT zatwierdzona)
      INTO v_uslugi_all, v_uslugi_niewykonane, v_uslugi_niezatw
      FROM zlecenia_pozycje_uslug
     WHERE zlecenie_id = p_zlecenie_id;

    SELECT
        COUNT(*),
        COUNT(*) FILTER (WHERE status IN ('zamowiona_mm', 'zamowiona_dostawa')),
        COUNT(*) FILTER (WHERE status <> 'pobrana'),
        COUNT(*) FILTER (WHERE NOT zatwierdzona)
      INTO v_czesci_all, v_czesci_zamowione, v_czesci_niepobrane, v_czesci_niezatw
      FROM zlecenia_uzyte_czesci
     WHERE zlecenie_id = p_zlecenie_id;

    -- Usunięcie wszystkich pozycji ze zlecenia cofa je do etapu diagnozy ('przyjete')
    IF (v_uslugi_all + v_czesci_all) = 0 THEN
        IF v_status <> 'przyjete' OR v_zatwierdzony OR EXISTS (
            SELECT 1 FROM zlecenia WHERE id = p_zlecenie_id AND data_zakonczenia IS NOT NULL
        ) THEN
            UPDATE zlecenia
               SET status = 'przyjete',
                   kosztorys_zatwierdzony = FALSE,
                   data_zakonczenia = NULL
             WHERE id = p_zlecenie_id;
        END IF;
        RETURN;
    END IF;

    IF NOT v_zatwierdzony THEN
        RETURN;
    END IF;

    IF (v_uslugi_niezatw + v_czesci_niezatw) > 0 THEN
        v_nowy_status := 'do_akceptacji';
    ELSIF v_czesci_zamowione > 0 THEN
        v_nowy_status := 'oczekuje_na_czesci';
    ELSIF (v_uslugi_all + v_czesci_all) > 0 AND v_uslugi_niewykonane = 0 AND v_czesci_niepobrane = 0 THEN
        v_nowy_status := 'gotowe';
    ELSE
        v_nowy_status := 'w_trakcie';
    END IF;

    IF v_nowy_status = 'gotowe' THEN
        UPDATE zlecenia
           SET status = 'gotowe',
               data_zakonczenia = COALESCE(data_zakonczenia, CURRENT_TIMESTAMP)
         WHERE id = p_zlecenie_id
           AND (status <> 'gotowe' OR data_zakonczenia IS NULL);
    ELSE
        UPDATE zlecenia
           SET status = v_nowy_status,
               data_zakonczenia = NULL
         WHERE id = p_zlecenie_id
           AND (status <> v_nowy_status OR data_zakonczenia IS NOT NULL);
    END IF;
END;
$$;

-- 9.4. Wyzwalacze dla tabeli zlecenia_uzyte_czesci
CREATE OR REPLACE FUNCTION fn_trg_zuzycie_czesci_magazyn()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_serwis_id BIGINT;
    v_status VARCHAR(30);
    v_zlecenie_id BIGINT;
BEGIN
    v_zlecenie_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.zlecenie_id ELSE NEW.zlecenie_id END;

    SELECT serwis_id, status
      INTO v_serwis_id, v_status
      FROM zlecenia
     WHERE id = v_zlecenie_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono zlecenia o ID %.', v_zlecenie_id;
    END IF;

    IF v_status IN ('wydane', 'anulowane') THEN
        RAISE EXCEPTION 'Nie można modyfikować części w zamkniętym lub anulowanym zleceniu (status: %).', v_status;
    END IF;

    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        IF NEW.ilosc <= 0 THEN
            RAISE EXCEPTION 'Ilość części musi być większa od zera.';
        END IF;

        IF NEW.cena_sprzedazy_jednostkowa < 0 THEN
            RAISE EXCEPTION 'Cena sprzedaży części nie może być ujemna.';
        END IF;

        RETURN NEW;
    ELSIF TG_OP = 'DELETE' THEN
        -- Zwrot na magazyn następuje wyłącznie dla części faktycznie pobranych
        IF OLD.status = 'pobrana' THEN
            INSERT INTO magazyn_stany (serwis_id, czesc_id, ilosc, stan_minimalny)
            VALUES (v_serwis_id, OLD.czesc_id, OLD.ilosc, 0)
            ON CONFLICT (serwis_id, czesc_id)
            DO UPDATE SET ilosc = magazyn_stany.ilosc + EXCLUDED.ilosc;
        END IF;

        RETURN OLD;
    END IF;

    RETURN NULL;
END;
$$;

CREATE TRIGGER trg_zuzycie_czesci_magazyn
BEFORE INSERT OR UPDATE OR DELETE ON zlecenia_uzyte_czesci
FOR EACH ROW
EXECUTE FUNCTION fn_trg_zuzycie_czesci_magazyn();

CREATE OR REPLACE FUNCTION fn_trg_przelicz_status_po_czesciach()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM fn_przelicz_status_zlecenia(
        CASE WHEN TG_OP = 'DELETE' THEN OLD.zlecenie_id ELSE NEW.zlecenie_id END
    );
    RETURN NULL;
END;
$$;

CREATE TRIGGER trg_przelicz_status_po_czesciach
AFTER INSERT OR UPDATE OR DELETE ON zlecenia_uzyte_czesci
FOR EACH ROW
EXECUTE FUNCTION fn_trg_przelicz_status_po_czesciach();

-- 9.5. Wyzwalacze dla tabeli zlecenia_pozycje_uslug
CREATE OR REPLACE FUNCTION fn_trg_blokada_uslug_zamkniete()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_status VARCHAR(30);
    v_zatwierdzony BOOLEAN;
    v_zlecenie_id BIGINT;
BEGIN
    v_zlecenie_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.zlecenie_id ELSE NEW.zlecenie_id END;

    SELECT status, kosztorys_zatwierdzony
      INTO v_status, v_zatwierdzony
      FROM zlecenia
     WHERE id = v_zlecenie_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono zlecenia o ID %.', v_zlecenie_id;
    END IF;

    IF v_status IN ('wydane', 'anulowane') THEN
        RAISE EXCEPTION 'Nie można modyfikować usług w zamkniętym lub anulowanym zleceniu (status: %).', v_status;
    END IF;

    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        IF NEW.planowane_rbg <= 0 THEN
            RAISE EXCEPTION 'Planowana liczba roboczogodzin musi być większa od zera.';
        END IF;

        IF NEW.zastosowana_cena_robocizny < 0 THEN
            RAISE EXCEPTION 'Cena robocizny nie może być ujemna.';
        END IF;

        IF NEW.wykonana THEN
            IF NOT NEW.zatwierdzona THEN
                RAISE EXCEPTION 'Nie można oznaczyć usługi jako wykonanej przed jej zatwierdzeniem przez klienta.';
            END IF;
            IF NEW.przepracowane_rbg <= 0 THEN
                RAISE EXCEPTION 'Podaj rzeczywistą liczbę przepracowanych roboczogodzin (> 0).';
            END IF;
        END IF;

        RETURN NEW;
    END IF;

    RETURN OLD;
END;
$$;

CREATE TRIGGER trg_blokada_uslug_zamkniete
BEFORE INSERT OR UPDATE OR DELETE ON zlecenia_pozycje_uslug
FOR EACH ROW
EXECUTE FUNCTION fn_trg_blokada_uslug_zamkniete();

CREATE OR REPLACE FUNCTION fn_trg_przelicz_status_po_uslugach()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM fn_przelicz_status_zlecenia(
        CASE WHEN TG_OP = 'DELETE' THEN OLD.zlecenie_id ELSE NEW.zlecenie_id END
    );
    RETURN NULL;
END;
$$;

CREATE TRIGGER trg_przelicz_status_po_uslugach
AFTER INSERT OR UPDATE OR DELETE ON zlecenia_pozycje_uslug
FOR EACH ROW
EXECUTE FUNCTION fn_trg_przelicz_status_po_uslugach();

-- 9.6. Wyzwalacz: data zakończenia i blokada cofania zamkniętego zlecenia
CREATE OR REPLACE FUNCTION fn_trg_auto_data_zakonczenia()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.status IN ('wydane', 'anulowane') AND NEW.status <> OLD.status THEN
        RAISE EXCEPTION 'Nie można zmienić statusu zlecenia już zamkniętego lub anulowanego (% -> %).', OLD.status, NEW.status;
    END IF;

    IF NEW.status IN ('gotowe', 'wydane', 'anulowane') AND NEW.data_zakonczenia IS NULL THEN
        NEW.data_zakonczenia := CURRENT_TIMESTAMP;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_auto_data_zakonczenia
BEFORE UPDATE ON zlecenia
FOR EACH ROW
EXECUTE FUNCTION fn_trg_auto_data_zakonczenia();

-- 9.7. Funkcja: pobierz zatwierdzoną część wyłącznie z magazynu lokalnego (po akceptacji i dostawie)
CREATE OR REPLACE FUNCTION fn_pobierz_czesc_z_magazynu(
    p_pozycja_id BIGINT
)
RETURNS TEXT
LANGUAGE plpgsql
AS $$
DECLARE
    v_poz RECORD;
    v_serwis_id BIGINT;
    v_zlecenie_status VARCHAR(30);
    v_stan_lokalny NUMERIC(10, 3);
    v_czesc_nazwa VARCHAR(100);
BEGIN
    SELECT *
      INTO v_poz
      FROM zlecenia_uzyte_czesci
     WHERE id = p_pozycja_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono pozycji części o ID %.', p_pozycja_id;
    END IF;

    SELECT serwis_id, status
      INTO v_serwis_id, v_zlecenie_status
      FROM zlecenia
     WHERE id = v_poz.zlecenie_id
     FOR UPDATE;

    IF v_zlecenie_status IN ('wydane', 'anulowane') THEN
        RAISE EXCEPTION 'Nie można pobierać części w zamkniętym zleceniu.';
    END IF;

    IF NOT v_poz.zatwierdzona THEN
        RAISE EXCEPTION 'Ta część musi zostać najpierw zatwierdzona przez klienta przed pobraniem z magazynu.';
    END IF;

    IF v_poz.status <> 'planowana' THEN
        RAISE EXCEPTION 'Ta część nie jest jeszcze dostępna do pobrania z magazynu lokalnego (status: %).', v_poz.status;
    END IF;

    SELECT nazwa INTO v_czesc_nazwa FROM czesci WHERE id = v_poz.czesc_id;

    SELECT ilosc
      INTO v_stan_lokalny
      FROM magazyn_stany
     WHERE serwis_id = v_serwis_id
       AND czesc_id = v_poz.czesc_id
       FOR UPDATE;

    IF NOT FOUND OR COALESCE(v_stan_lokalny, 0) < v_poz.ilosc THEN
        RAISE EXCEPTION 'Brak wystarczającej ilości części „%” w magazynie lokalnym (dostępne: %, wymagane: %).',
            v_czesc_nazwa, COALESCE(v_stan_lokalny, 0), v_poz.ilosc;
    END IF;

    UPDATE zlecenia_uzyte_czesci
       SET status = 'pobrana'
     WHERE id = p_pozycja_id;

    UPDATE magazyn_stany
       SET ilosc = ilosc - v_poz.ilosc
     WHERE serwis_id = v_serwis_id
       AND czesc_id = v_poz.czesc_id;

    RETURN 'Pobrano ' || v_poz.ilosc || ' części „' || v_czesc_nazwa || '” z magazynu lokalnego.';
END;
$$;

-- 9.8. Procedury cyklu życia zlecenia
CREATE OR REPLACE PROCEDURE sp_wyslij_kosztorys(p_zlecenie_id BIGINT)
LANGUAGE plpgsql
AS $$
DECLARE
    v_status VARCHAR(30);
    v_liczba_poz INT;
BEGIN
    SELECT status INTO v_status FROM zlecenia WHERE id = p_zlecenie_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono zlecenia o ID %.', p_zlecenie_id;
    END IF;
    IF v_status <> 'przyjete' THEN
        RAISE EXCEPTION 'Kosztorys można wysłać tylko dla zlecenia w statusie „przyjete” (obecny: %).', v_status;
    END IF;

    SELECT
        (SELECT COUNT(*) FROM zlecenia_pozycje_uslug WHERE zlecenie_id = p_zlecenie_id)
        + (SELECT COUNT(*) FROM zlecenia_uzyte_czesci WHERE zlecenie_id = p_zlecenie_id)
      INTO v_liczba_poz;

    IF v_liczba_poz = 0 THEN
        RAISE EXCEPTION 'Dodaj co najmniej jedną planowaną usługę lub część przed wysłaniem kosztorysu do klienta.';
    END IF;

    UPDATE zlecenia SET status = 'do_akceptacji' WHERE id = p_zlecenie_id;
END;
$$;

CREATE OR REPLACE PROCEDURE sp_zatwierdz_kosztorys(p_zlecenie_id BIGINT)
LANGUAGE plpgsql
AS $$
DECLARE
    v_serwis_id BIGINT;
    v_status VARCHAR(30);
    v_poz RECORD;
    v_stan_lokalny NUMERIC(10, 3);
    v_zarezerwowane NUMERIC(10, 3);
    v_wolny_stan NUMERIC(10, 3);
    v_brak NUMERIC(10, 3);
    v_zrodlo_id BIGINT;
    v_nadmiar NUMERIC(10, 3);
    v_do_przesuniecia NUMERIC(10, 3);
    v_reszta NUMERIC(10, 3);
    v_prac_zrodlo_id BIGINT;
    v_mm_id BIGINT;
    v_dostawca_id BIGINT;
    v_cena_zakupu NUMERIC(8, 2);
    v_dostawa_id BIGINT;
BEGIN
    SELECT serwis_id, status
      INTO v_serwis_id, v_status
      FROM zlecenia
     WHERE id = p_zlecenie_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono zlecenia o ID %.', p_zlecenie_id;
    END IF;
    IF v_status <> 'do_akceptacji' THEN
        RAISE EXCEPTION 'Zatwierdzić można tylko zlecenie czekające na akceptację kosztorysu (obecny status: %).', v_status;
    END IF;

    IF (
        (SELECT COUNT(*) FROM zlecenia_pozycje_uslug WHERE zlecenie_id = p_zlecenie_id)
        + (SELECT COUNT(*) FROM zlecenia_uzyte_czesci WHERE zlecenie_id = p_zlecenie_id)
    ) = 0 THEN
        RAISE EXCEPTION 'Nie można zatwierdzić pustego kosztorysu bez usług i części.';
    END IF;

    UPDATE zlecenia_pozycje_uslug
       SET zatwierdzona = TRUE
     WHERE zlecenie_id = p_zlecenie_id
       AND NOT zatwierdzona;

    -- Dla każdej nowo zatwierdzonej części: sprawdź wolny stan lokalny; jeśli brakuje -> auto MM lub auto dostawa
    FOR v_poz IN
        SELECT id, czesc_id, ilosc, cena_sprzedazy_jednostkowa
          FROM zlecenia_uzyte_czesci
         WHERE zlecenie_id = p_zlecenie_id
           AND NOT zatwierdzona
         ORDER BY id
    LOOP
        SELECT ilosc
          INTO v_stan_lokalny
          FROM magazyn_stany
         WHERE serwis_id = v_serwis_id
           AND czesc_id = v_poz.czesc_id
           FOR UPDATE;

        SELECT COALESCE(SUM(zuc.ilosc), 0)
          INTO v_zarezerwowane
          FROM zlecenia_uzyte_czesci zuc
          JOIN zlecenia z ON z.id = zuc.zlecenie_id
         WHERE z.serwis_id = v_serwis_id
           AND z.status NOT IN ('wydane', 'anulowane')
           AND zuc.czesc_id = v_poz.czesc_id
           AND zuc.zatwierdzona = TRUE
           AND zuc.status = 'planowana'
           AND zuc.id <> v_poz.id;

        v_wolny_stan := GREATEST(COALESCE(v_stan_lokalny, 0) - COALESCE(v_zarezerwowane, 0), 0);

        IF v_wolny_stan >= v_poz.ilosc THEN
            -- Dostępna lokalnie -> gotowa do pobrania przez mechanika z lokalnego magazynu
            UPDATE zlecenia_uzyte_czesci
               SET zatwierdzona = TRUE
             WHERE id = v_poz.id;
        ELSE
            v_brak := v_poz.ilosc - v_wolny_stan;
            v_mm_id := NULL;
            v_dostawa_id := NULL;

            -- 1) Szukaj innej filii z bezpiecznym nadmiarem ponad minimum i jej rezerwacje
            SELECT
                ms.serwis_id,
                (ms.ilosc - ms.stan_minimalny - COALESCE((
                    SELECT SUM(zuc_s.ilosc)
                      FROM zlecenia_uzyte_czesci zuc_s
                      JOIN zlecenia z_s ON z_s.id = zuc_s.zlecenie_id
                     WHERE z_s.serwis_id = ms.serwis_id
                       AND z_s.status NOT IN ('wydane', 'anulowane')
                       AND zuc_s.czesc_id = v_poz.czesc_id
                       AND zuc_s.zatwierdzona = TRUE
                       AND zuc_s.status = 'planowana'
                ), 0)) AS nadmiar
              INTO v_zrodlo_id, v_nadmiar
              FROM magazyn_stany ms
             WHERE ms.czesc_id = v_poz.czesc_id
               AND ms.serwis_id <> v_serwis_id
               AND (ms.ilosc - ms.stan_minimalny - COALESCE((
                   SELECT SUM(zuc_s.ilosc)
                     FROM zlecenia_uzyte_czesci zuc_s
                     JOIN zlecenia z_s ON z_s.id = zuc_s.zlecenie_id
                    WHERE z_s.serwis_id = ms.serwis_id
                      AND z_s.status NOT IN ('wydane', 'anulowane')
                      AND zuc_s.czesc_id = v_poz.czesc_id
                      AND zuc_s.zatwierdzona = TRUE
                      AND zuc_s.status = 'planowana'
               ), 0)) > 0
             ORDER BY nadmiar DESC, ms.serwis_id ASC
             LIMIT 1
             FOR UPDATE OF ms;

            IF FOUND AND v_nadmiar > 0 THEN
                v_do_przesuniecia := LEAST(v_brak, v_nadmiar);
                v_reszta := v_brak - v_do_przesuniecia;

                SELECT id
                  INTO v_prac_zrodlo_id
                  FROM pracownicy
                 WHERE serwis_id = v_zrodlo_id
                 ORDER BY CASE WHEN stanowisko_id = 2 THEN 0 ELSE 1 END, id
                 LIMIT 1;

                IF v_prac_zrodlo_id IS NULL THEN
                    SELECT id INTO v_prac_zrodlo_id FROM pracownicy ORDER BY id LIMIT 1;
                END IF;

                UPDATE magazyn_stany
                   SET ilosc = ilosc - v_do_przesuniecia
                 WHERE serwis_id = v_zrodlo_id
                   AND czesc_id = v_poz.czesc_id;

                INSERT INTO przesuniecia_magazynowe (
                    serwis_zrodlowy_id,
                    serwis_docelowy_id,
                    pracownik_wydajacy_id,
                    data_wyslania,
                    status
                ) VALUES (
                    v_zrodlo_id,
                    v_serwis_id,
                    v_prac_zrodlo_id,
                    CURRENT_TIMESTAMP,
                    'w_drodze'
                )
                RETURNING id INTO v_mm_id;

                INSERT INTO przesuniecia_magazynowe_pozycje (przesuniecie_id, czesc_id, ilosc)
                VALUES (v_mm_id, v_poz.czesc_id, v_do_przesuniecia);
            ELSE
                v_reszta := v_brak;
            END IF;

            -- 2) Jeśli po przesunięciu MM nadal brakuje ilości -> zamów wyłącznie pozostałą różnicę
            IF v_reszta > 0 THEN
                SELECT cd.dostawca_id, cd.cena_zakupu_netto
                  INTO v_dostawca_id, v_cena_zakupu
                  FROM czesci_dostawcy cd
                 WHERE cd.czesc_id = v_poz.czesc_id
                 ORDER BY cd.cena_zakupu_netto ASC, cd.czas_dostawy_dni ASC, cd.dostawca_id ASC
                 LIMIT 1;

                IF NOT FOUND THEN
                    SELECT id
                      INTO v_dostawca_id
                      FROM dostawcy
                     ORDER BY id
                     LIMIT 1;

                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Brak zdefiniowanych dostawców w bazie danych — nie można utworzyć zamówienia zewnętrznego.';
                    END IF;

                    v_cena_zakupu := ROUND(v_poz.cena_sprzedazy_jednostkowa * 0.70, 2);
                END IF;

                INSERT INTO dostawy (
                    dostawca_id,
                    serwis_id,
                    nr_faktury_dostawcy,
                    data_zamowienia,
                    status
                ) VALUES (
                    v_dostawca_id,
                    v_serwis_id,
                    'AUTO-ZL-' || p_zlecenie_id,
                    CURRENT_TIMESTAMP,
                    'zamowione'
                )
                RETURNING id INTO v_dostawa_id;

                INSERT INTO dostawy_pozycje (
                    dostawa_id,
                    czesc_id,
                    ilosc_zamowiona,
                    ilosc_przyjeta,
                    cena_zakupu_netto
                ) VALUES (
                    v_dostawa_id,
                    v_poz.czesc_id,
                    v_reszta,
                    0.000,
                    v_cena_zakupu
                );
            END IF;

            IF v_mm_id IS NOT NULL AND v_dostawa_id IS NOT NULL THEN
                UPDATE zlecenia_uzyte_czesci
                   SET zatwierdzona = TRUE,
                       status = 'zamowiona_dostawa',
                       przesuniecie_id = v_mm_id,
                       dostawa_id = v_dostawa_id
                 WHERE id = v_poz.id;
            ELSIF v_mm_id IS NOT NULL THEN
                UPDATE zlecenia_uzyte_czesci
                   SET zatwierdzona = TRUE,
                       status = 'zamowiona_mm',
                       przesuniecie_id = v_mm_id
                 WHERE id = v_poz.id;
            ELSE
                UPDATE zlecenia_uzyte_czesci
                   SET zatwierdzona = TRUE,
                       status = 'zamowiona_dostawa',
                       dostawa_id = v_dostawa_id
                 WHERE id = v_poz.id;
            END IF;
        END IF;
    END LOOP;

    UPDATE zlecenia
       SET kosztorys_zatwierdzony = TRUE
     WHERE id = p_zlecenie_id;

    PERFORM fn_przelicz_status_zlecenia(p_zlecenie_id);
END;
$$;

CREATE OR REPLACE PROCEDURE sp_odrzuc_propozycje(p_zlecenie_id BIGINT)
LANGUAGE plpgsql
AS $$
DECLARE
    v_status VARCHAR(30);
    v_zatwierdzony BOOLEAN;
BEGIN
    SELECT status, kosztorys_zatwierdzony
      INTO v_status, v_zatwierdzony
      FROM zlecenia
     WHERE id = p_zlecenie_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono zlecenia o ID %.', p_zlecenie_id;
    END IF;

    IF v_status <> 'do_akceptacji' OR NOT v_zatwierdzony THEN
        RAISE EXCEPTION 'Odrzucić dodatkowe propozycje można tylko dla zlecenia z już zatwierdzonym kosztorysem pierwotnym oczekującego na akceptację aneksu.';
    END IF;

    DELETE FROM zlecenia_pozycje_uslug
     WHERE zlecenie_id = p_zlecenie_id
       AND NOT zatwierdzona;

    DELETE FROM zlecenia_uzyte_czesci
     WHERE zlecenie_id = p_zlecenie_id
       AND NOT zatwierdzona;

    PERFORM fn_przelicz_status_zlecenia(p_zlecenie_id);
END;
$$;

CREATE OR REPLACE PROCEDURE sp_wydaj_zlecenie(p_zlecenie_id BIGINT)
LANGUAGE plpgsql
AS $$
DECLARE
    v_status VARCHAR(30);
BEGIN
    SELECT status INTO v_status FROM zlecenia WHERE id = p_zlecenie_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono zlecenia o ID %.', p_zlecenie_id;
    END IF;
    IF v_status <> 'gotowe' THEN
        RAISE EXCEPTION 'Wydać klientowi można wyłącznie pojazd w statusie „gotowe” (obecny: %).', v_status;
    END IF;

    UPDATE zlecenia
       SET status = 'wydane',
           data_zakonczenia = COALESCE(data_zakonczenia, CURRENT_TIMESTAMP)
     WHERE id = p_zlecenie_id;
END;
$$;

CREATE OR REPLACE PROCEDURE sp_anuluj_zlecenie(p_zlecenie_id BIGINT)
LANGUAGE plpgsql
AS $$
DECLARE
    v_serwis_id BIGINT;
    v_status VARCHAR(30);
    v_poz RECORD;
BEGIN
    SELECT serwis_id, status
      INTO v_serwis_id, v_status
      FROM zlecenia
     WHERE id = p_zlecenie_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono zlecenia o ID %.', p_zlecenie_id;
    END IF;
    IF v_status IN ('wydane', 'anulowane') THEN
        RAISE EXCEPTION 'Nie można anulować zlecenia o statusie „%”.', v_status;
    END IF;

    -- Zwróć na magazyn wszystkie pobrane wcześniej części
    FOR v_poz IN
        SELECT id, czesc_id, ilosc
          FROM zlecenia_uzyte_czesci
         WHERE zlecenie_id = p_zlecenie_id
           AND status = 'pobrana'
    LOOP
        INSERT INTO magazyn_stany (serwis_id, czesc_id, ilosc, stan_minimalny)
        VALUES (v_serwis_id, v_poz.czesc_id, v_poz.ilosc, 0)
        ON CONFLICT (serwis_id, czesc_id)
        DO UPDATE SET ilosc = magazyn_stany.ilosc + EXCLUDED.ilosc;

        UPDATE zlecenia_uzyte_czesci
           SET status = 'planowana'
         WHERE id = v_poz.id;
    END LOOP;

    -- Odłącz powiązania z oczekującymi zamówieniami
    UPDATE zlecenia_uzyte_czesci
       SET status = 'planowana',
           przesuniecie_id = NULL,
           dostawa_id = NULL
     WHERE zlecenie_id = p_zlecenie_id
       AND status IN ('zamowiona_mm', 'zamowiona_dostawa');

    UPDATE zlecenia
       SET status = 'anulowane',
           data_zakonczenia = COALESCE(data_zakonczenia, CURRENT_TIMESTAMP)
     WHERE id = p_zlecenie_id;
END;
$$;

-- 9.9. Procedura: atomowe przyjęcie dostawy (z automatycznym pobraniem czekających części do zleceń)
CREATE OR REPLACE PROCEDURE sp_przyjmij_dostawe(p_dostawa_id BIGINT)
LANGUAGE plpgsql
AS $$
DECLARE
    v_serwis_id BIGINT;
    v_status VARCHAR(30);
    v_liczba_pozycji INT;
    v_poz RECORD;
    v_zl_poz RECORD;
    v_do_przyjecia NUMERIC(10, 3);
    v_stan NUMERIC(10, 3);
BEGIN
    SELECT serwis_id, status
      INTO v_serwis_id, v_status
      FROM dostawy
     WHERE id = p_dostawa_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono dostawy o ID %.', p_dostawa_id;
    END IF;

    IF v_status IN ('przyjete_calkowicie', 'anulowane') THEN
        RAISE EXCEPTION 'Dostawa o ID % ma status "%", który nie pozwala na przyjęcie.', p_dostawa_id, v_status;
    END IF;

    SELECT COUNT(*)
      INTO v_liczba_pozycji
      FROM dostawy_pozycje
     WHERE dostawa_id = p_dostawa_id;

    IF v_liczba_pozycji = 0 THEN
        RAISE EXCEPTION 'Dostawa o ID % nie zawiera żadnych pozycji do przyjęcia.', p_dostawa_id;
    END IF;

    FOR v_poz IN
        SELECT id, czesc_id, ilosc_zamowiona, ilosc_przyjeta
          FROM dostawy_pozycje
         WHERE dostawa_id = p_dostawa_id
    LOOP
        v_do_przyjecia := v_poz.ilosc_zamowiona - v_poz.ilosc_przyjeta;

        IF v_do_przyjecia > 0 THEN
            UPDATE dostawy_pozycje
               SET ilosc_przyjeta = ilosc_zamowiona
             WHERE id = v_poz.id;

            INSERT INTO magazyn_stany (serwis_id, czesc_id, ilosc, stan_minimalny)
            VALUES (v_serwis_id, v_poz.czesc_id, v_do_przyjecia, 0)
            ON CONFLICT (serwis_id, czesc_id)
            DO UPDATE SET ilosc = magazyn_stany.ilosc + EXCLUDED.ilosc;
        END IF;
    END LOOP;

    UPDATE dostawy
       SET status = 'przyjete_calkowicie',
           data_przyjecia = CURRENT_TIMESTAMP
     WHERE id = p_dostawa_id;

    -- Towar trafił do lokalnego magazynu -> sprawdź czy nie czeka jeszcze powiązane MM
    UPDATE zlecenia_uzyte_czesci zuc
       SET status = CASE
           WHEN zuc.przesuniecie_id IS NOT NULL AND EXISTS (
               SELECT 1
                 FROM przesuniecia_magazynowe pm
                WHERE pm.id = zuc.przesuniecie_id
                  AND pm.status = 'w_drodze'
           ) THEN 'zamowiona_mm'
           ELSE 'planowana'
       END
      FROM zlecenia z
     WHERE zuc.zlecenie_id = z.id
       AND zuc.dostawa_id = p_dostawa_id
       AND zuc.status = 'zamowiona_dostawa'
       AND z.status NOT IN ('wydane', 'anulowane');
END;
$$;

-- 9.10. Procedury przesunięć międzymagazynowych (MM)
CREATE OR REPLACE PROCEDURE sp_wyslij_przesuniecie_mm(
    p_serwis_zrodlowy_id BIGINT,
    p_serwis_docelowy_id BIGINT,
    p_pracownik_wydajacy_id BIGINT,
    p_czesc_id BIGINT,
    p_ilosc NUMERIC
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_stan NUMERIC(10, 3);
    v_przesuniecie_id BIGINT;
BEGIN
    IF p_serwis_zrodlowy_id = p_serwis_docelowy_id THEN
        RAISE EXCEPTION 'Serwis źródłowy i docelowy muszą być różne.';
    END IF;

    IF p_ilosc IS NULL OR p_ilosc <= 0 THEN
        RAISE EXCEPTION 'Ilość przesuwanej części musi być większa od zera.';
    END IF;

    SELECT ilosc
      INTO v_stan
      FROM magazyn_stany
     WHERE serwis_id = p_serwis_zrodlowy_id
       AND czesc_id = p_czesc_id
       FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Brak wybranej części w magazynie źródłowym.';
    END IF;

    IF v_stan < p_ilosc THEN
        RAISE EXCEPTION 'Niewystarczający stan w magazynie źródłowym! Dostępne: %, próba wysłania: %.', v_stan, p_ilosc;
    END IF;

    UPDATE magazyn_stany
       SET ilosc = ilosc - p_ilosc
     WHERE serwis_id = p_serwis_zrodlowy_id
       AND czesc_id = p_czesc_id;

    INSERT INTO przesuniecia_magazynowe (
        serwis_zrodlowy_id,
        serwis_docelowy_id,
        pracownik_wydajacy_id,
        data_wyslania,
        status
    ) VALUES (
        p_serwis_zrodlowy_id,
        p_serwis_docelowy_id,
        p_pracownik_wydajacy_id,
        CURRENT_TIMESTAMP,
        'w_drodze'
    )
    RETURNING id INTO v_przesuniecie_id;

    INSERT INTO przesuniecia_magazynowe_pozycje (przesuniecie_id, czesc_id, ilosc)
    VALUES (v_przesuniecie_id, p_czesc_id, p_ilosc);
END;
$$;

CREATE OR REPLACE PROCEDURE sp_odbierz_przesuniecie_mm(
    p_przesuniecie_id BIGINT,
    p_pracownik_odbierajacy_id BIGINT
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_serwis_docelowy_id BIGINT;
    v_status VARCHAR(30);
    v_poz RECORD;
    v_zl_poz RECORD;
    v_stan NUMERIC(10, 3);
BEGIN
    SELECT serwis_docelowy_id, status
      INTO v_serwis_docelowy_id, v_status
      FROM przesuniecia_magazynowe
     WHERE id = p_przesuniecie_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono przesunięcia MM o ID %.', p_przesuniecie_id;
    END IF;

    IF v_status <> 'w_drodze' THEN
        RAISE EXCEPTION 'Można odebrać tylko przesunięcie w statusie "w_drodze" (obecny: "%").', v_status;
    END IF;

    UPDATE przesuniecia_magazynowe
       SET status = 'odebrane',
           pracownik_odbierajacy_id = p_pracownik_odbierajacy_id,
           data_odebrania = CURRENT_TIMESTAMP
     WHERE id = p_przesuniecie_id;

    FOR v_poz IN
        SELECT czesc_id, ilosc
          FROM przesuniecia_magazynowe_pozycje
         WHERE przesuniecie_id = p_przesuniecie_id
    LOOP
        INSERT INTO magazyn_stany (serwis_id, czesc_id, ilosc, stan_minimalny)
        VALUES (v_serwis_docelowy_id, v_poz.czesc_id, v_poz.ilosc, 0)
        ON CONFLICT (serwis_id, czesc_id)
        DO UPDATE SET ilosc = magazyn_stany.ilosc + EXCLUDED.ilosc;
    END LOOP;

    -- Towar trafił do lokalnego magazynu -> oznacz jako planowana tylko jeśli nie czeka jeszcze powiązana dostawa
    UPDATE zlecenia_uzyte_czesci zuc
       SET status = 'planowana'
      FROM zlecenia z
     WHERE zuc.zlecenie_id = z.id
       AND zuc.przesuniecie_id = p_przesuniecie_id
       AND zuc.status = 'zamowiona_mm'
       AND z.status NOT IN ('wydane', 'anulowane')
       AND (
           zuc.dostawa_id IS NULL
           OR EXISTS (
               SELECT 1
                 FROM dostawy d
                WHERE d.id = zuc.dostawa_id
                  AND d.status = 'przyjete_calkowicie'
           )
       );
END;
$$;

CREATE OR REPLACE PROCEDURE sp_odrzuc_przesuniecie_mm(
    p_przesuniecie_id BIGINT,
    p_pracownik_odbierajacy_id BIGINT
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_serwis_zrodlowy_id BIGINT;
    v_serwis_docelowy_id BIGINT;
    v_status VARCHAR(30);
    v_poz RECORD;
    v_zuc RECORD;
    v_ilosc_mm NUMERIC(10, 3);
    v_dost_status VARCHAR(30);
    v_dostawca_id BIGINT;
    v_cena_zakupu NUMERIC(8, 2);
    v_dostawa_id BIGINT;
BEGIN
    SELECT serwis_zrodlowy_id, serwis_docelowy_id, status
      INTO v_serwis_zrodlowy_id, v_serwis_docelowy_id, v_status
      FROM przesuniecia_magazynowe
     WHERE id = p_przesuniecie_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Nie znaleziono przesunięcia MM o ID %.', p_przesuniecie_id;
    END IF;

    IF v_status <> 'w_drodze' THEN
        RAISE EXCEPTION 'Można odrzucić tylko przesunięcie w statusie "w_drodze" (obecny: "%").', v_status;
    END IF;

    UPDATE przesuniecia_magazynowe
       SET status = 'odrzucone',
           pracownik_odbierajacy_id = p_pracownik_odbierajacy_id,
           data_odebrania = CURRENT_TIMESTAMP
     WHERE id = p_przesuniecie_id;

    FOR v_poz IN
        SELECT czesc_id, ilosc
          FROM przesuniecia_magazynowe_pozycje
         WHERE przesuniecie_id = p_przesuniecie_id
    LOOP
        INSERT INTO magazyn_stany (serwis_id, czesc_id, ilosc, stan_minimalny)
        VALUES (v_serwis_zrodlowy_id, v_poz.czesc_id, v_poz.ilosc, 0)
        ON CONFLICT (serwis_id, czesc_id)
        DO UPDATE SET ilosc = magazyn_stany.ilosc + EXCLUDED.ilosc;
    END LOOP;

    -- Dla otwartych zleceń podpiętych pod odrzucone MM utwórz/powiększ dostawę zewnętrzną
    FOR v_zuc IN
        SELECT zuc.id, zuc.zlecenie_id, zuc.czesc_id, zuc.ilosc,
               zuc.cena_sprzedazy_jednostkowa, zuc.dostawa_id
          FROM zlecenia_uzyte_czesci zuc
          JOIN zlecenia z ON z.id = zuc.zlecenie_id
         WHERE zuc.przesuniecie_id = p_przesuniecie_id
           AND z.status NOT IN ('wydane', 'anulowane')
    LOOP
        SELECT ilosc
          INTO v_ilosc_mm
          FROM przesuniecia_magazynowe_pozycje
         WHERE przesuniecie_id = p_przesuniecie_id
           AND czesc_id = v_zuc.czesc_id
         LIMIT 1;

        v_ilosc_mm := COALESCE(v_ilosc_mm, v_zuc.ilosc);
        v_dost_status := NULL;

        IF v_zuc.dostawa_id IS NOT NULL THEN
            SELECT status INTO v_dost_status FROM dostawy WHERE id = v_zuc.dostawa_id;
        END IF;

        IF v_zuc.dostawa_id IS NOT NULL AND v_dost_status = 'zamowione' THEN
            UPDATE dostawy_pozycje
               SET ilosc_zamowiona = ilosc_zamowiona + v_ilosc_mm
             WHERE dostawa_id = v_zuc.dostawa_id
               AND czesc_id = v_zuc.czesc_id;

            IF NOT FOUND THEN
                SELECT cd.cena_zakupu_netto
                  INTO v_cena_zakupu
                  FROM czesci_dostawcy cd
                 WHERE cd.czesc_id = v_zuc.czesc_id
                 ORDER BY cd.cena_zakupu_netto ASC, cd.czas_dostawy_dni ASC, cd.dostawca_id ASC
                 LIMIT 1;

                INSERT INTO dostawy_pozycje (
                    dostawa_id, czesc_id, ilosc_zamowiona, ilosc_przyjeta, cena_zakupu_netto
                ) VALUES (
                    v_zuc.dostawa_id, v_zuc.czesc_id, v_ilosc_mm, 0.000,
                    COALESCE(v_cena_zakupu, ROUND(v_zuc.cena_sprzedazy_jednostkowa * 0.70, 2))
                );
            END IF;

            UPDATE zlecenia_uzyte_czesci
               SET status = 'zamowiona_dostawa',
                   przesuniecie_id = NULL
             WHERE id = v_zuc.id;
        ELSE
            SELECT cd.dostawca_id, cd.cena_zakupu_netto
              INTO v_dostawca_id, v_cena_zakupu
              FROM czesci_dostawcy cd
             WHERE cd.czesc_id = v_zuc.czesc_id
             ORDER BY cd.cena_zakupu_netto ASC, cd.czas_dostawy_dni ASC, cd.dostawca_id ASC
             LIMIT 1;

            IF NOT FOUND THEN
                SELECT id INTO v_dostawca_id FROM dostawcy ORDER BY id LIMIT 1;
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Brak zdefiniowanych dostawców w bazie danych — nie można utworzyć zamówienia awaryjnego po odrzuceniu MM.';
                END IF;
                v_cena_zakupu := ROUND(v_zuc.cena_sprzedazy_jednostkowa * 0.70, 2);
            END IF;

            INSERT INTO dostawy (
                dostawca_id, serwis_id, nr_faktury_dostawcy, data_zamowienia, status
            ) VALUES (
                v_dostawca_id,
                v_serwis_docelowy_id,
                'AUTO-ZL-' || v_zuc.zlecenie_id,
                CURRENT_TIMESTAMP,
                'zamowione'
            )
            RETURNING id INTO v_dostawa_id;

            INSERT INTO dostawy_pozycje (
                dostawa_id, czesc_id, ilosc_zamowiona, ilosc_przyjeta, cena_zakupu_netto
            ) VALUES (
                v_dostawa_id, v_zuc.czesc_id, v_ilosc_mm, 0.000, v_cena_zakupu
            );

            UPDATE zlecenia_uzyte_czesci
               SET status = 'zamowiona_dostawa',
                   przesuniecie_id = NULL,
                   dostawa_id = v_dostawa_id
             WHERE id = v_zuc.id;
        END IF;
    END LOOP;
END;
$$;

-- 9.11. Funkcja tabelaryczna: raport przychodów i obciążenia placówek w zadanym okresie
CREATE OR REPLACE FUNCTION fn_raport_przychodow_serwisu(
    p_data_od TIMESTAMP DEFAULT NULL,
    p_data_do TIMESTAMP DEFAULT NULL
)
RETURNS TABLE (
    serwis_id BIGINT,
    serwis_nazwa VARCHAR,
    miasto VARCHAR,
    liczba_zlecen_wszystkich BIGINT,
    liczba_zlecen_aktywnych BIGINT,
    liczba_zlecen_zakonczonych BIGINT,
    przychod_robocizna NUMERIC(12, 2),
    przychod_czesci NUMERIC(12, 2),
    przychod_calkowity NUMERIC(12, 2)
)
LANGUAGE sql
STABLE
AS $$
    SELECT
        s.id AS serwis_id,
        s.nazwa AS serwis_nazwa,
        s.miasto,
        COUNT(v.zlecenie_id) AS liczba_zlecen_wszystkich,
        COUNT(v.zlecenie_id) FILTER (WHERE v.status IN ('przyjete', 'do_akceptacji', 'w_trakcie', 'oczekuje_na_czesci')) AS liczba_zlecen_aktywnych,
        COUNT(v.zlecenie_id) FILTER (WHERE v.status IN ('gotowe', 'wydane')) AS liczba_zlecen_zakonczonych,
        COALESCE(SUM(v.koszt_robocizny) FILTER (WHERE v.status IN ('gotowe', 'wydane')), 0.00)::NUMERIC(12, 2) AS przychod_robocizna,
        COALESCE(SUM(v.koszt_czesci) FILTER (WHERE v.status IN ('gotowe', 'wydane')), 0.00)::NUMERIC(12, 2) AS przychod_czesci,
        COALESCE(SUM(v.koszt_calkowity) FILTER (WHERE v.status IN ('gotowe', 'wydane')), 0.00)::NUMERIC(12, 2) AS przychod_calkowity
    FROM serwisy s
    LEFT JOIN v_podsumowanie_zlecen v
      ON v.serwis_id = s.id
     AND (p_data_od IS NULL OR v.data_przyjecia >= p_data_od)
     AND (p_data_do IS NULL OR v.data_przyjecia <= p_data_do)
    GROUP BY s.id, s.nazwa, s.miasto
    ORDER BY s.id;
$$;

-- 9.12. Automatyczne uzupełnianie stanów poniżej minimum (auto-MM lub auto-dostawa)
CREATE OR REPLACE FUNCTION fn_uzupelnij_do_minimum(
    p_serwis_id BIGINT,
    p_czesc_id BIGINT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_ilosc NUMERIC(10, 3);
    v_stan_minimalny NUMERIC(10, 3);
    v_w_drodze_dostawy NUMERIC(10, 3);
    v_w_drodze_mm NUMERIC(10, 3);
    v_zapotrzebowanie_zlecen NUMERIC(10, 3);
    v_prognozowany_stan NUMERIC(10, 3);
    v_brak NUMERIC(10, 3);
    v_src RECORD;
    v_do_przesuniecia NUMERIC(10, 3);
    v_prac_zrodlo_id BIGINT;
    v_mm_id BIGINT;
    v_dostawca_id BIGINT;
    v_cena_zakupu NUMERIC(8, 2);
    v_cena_sprzedazy NUMERIC(8, 2);
    v_dostawa_id BIGINT;
BEGIN
    SELECT ilosc, stan_minimalny
      INTO v_ilosc, v_stan_minimalny
      FROM magazyn_stany
     WHERE serwis_id = p_serwis_id
       AND czesc_id = p_czesc_id;

    IF NOT FOUND OR v_ilosc >= v_stan_minimalny THEN
        RETURN;
    END IF;

    -- Towar już w drodze z dostaw zewnętrznych
    SELECT COALESCE(SUM(dp.ilosc_zamowiona - dp.ilosc_przyjeta), 0)
      INTO v_w_drodze_dostawy
      FROM dostawy_pozycje dp
      JOIN dostawy d ON d.id = dp.dostawa_id
     WHERE d.serwis_id = p_serwis_id
       AND dp.czesc_id = p_czesc_id
       AND d.status IN ('zamowione', 'w_transporcie', 'przyjete_czesciowo')
       AND dp.ilosc_zamowiona > dp.ilosc_przyjeta;

    -- Towar już w drodze z przesunięć MM
    SELECT COALESCE(SUM(pmp.ilosc), 0)
      INTO v_w_drodze_mm
      FROM przesuniecia_magazynowe_pozycje pmp
      JOIN przesuniecia_magazynowe pm ON pm.id = pmp.przesuniecie_id
     WHERE pm.serwis_docelowy_id = p_serwis_id
       AND pmp.czesc_id = p_czesc_id
       AND pm.status = 'w_drodze';

    -- Zatwierdzone, jeszcze niepobrane części przypisane do otwartych zleceń
    SELECT COALESCE(SUM(zuc.ilosc), 0)
      INTO v_zapotrzebowanie_zlecen
      FROM zlecenia_uzyte_czesci zuc
      JOIN zlecenia z ON z.id = zuc.zlecenie_id
     WHERE z.serwis_id = p_serwis_id
       AND z.status NOT IN ('wydane', 'anulowane')
       AND zuc.czesc_id = p_czesc_id
       AND zuc.zatwierdzona = TRUE
       AND zuc.status IN ('planowana', 'zamowiona_mm', 'zamowiona_dostawa');

    v_prognozowany_stan := v_ilosc + v_w_drodze_dostawy + v_w_drodze_mm - v_zapotrzebowanie_zlecen;
    v_brak := v_stan_minimalny - v_prognozowany_stan;

    IF v_brak <= 0 THEN
        RETURN;
    END IF;

    -- 1) Preferuj przesunięcia MM ze wszystkich filii mających bezpieczny nadmiar ponad minimum i rezerwacje
    FOR v_src IN
        SELECT
            ms.serwis_id,
            (ms.ilosc - ms.stan_minimalny - COALESCE((
                SELECT SUM(zuc_s.ilosc)
                  FROM zlecenia_uzyte_czesci zuc_s
                  JOIN zlecenia z_s ON z_s.id = zuc_s.zlecenie_id
                 WHERE z_s.serwis_id = ms.serwis_id
                   AND z_s.status NOT IN ('wydane', 'anulowane')
                   AND zuc_s.czesc_id = p_czesc_id
                   AND zuc_s.zatwierdzona = TRUE
                   AND zuc_s.status = 'planowana'
            ), 0)) AS nadmiar
          FROM magazyn_stany ms
         WHERE ms.czesc_id = p_czesc_id
           AND ms.serwis_id <> p_serwis_id
           AND (ms.ilosc - ms.stan_minimalny - COALESCE((
               SELECT SUM(zuc_s.ilosc)
                 FROM zlecenia_uzyte_czesci zuc_s
                 JOIN zlecenia z_s ON z_s.id = zuc_s.zlecenie_id
                WHERE z_s.serwis_id = ms.serwis_id
                  AND z_s.status NOT IN ('wydane', 'anulowane')
                  AND zuc_s.czesc_id = p_czesc_id
                  AND zuc_s.zatwierdzona = TRUE
                  AND zuc_s.status = 'planowana'
           ), 0)) > 0
         ORDER BY nadmiar DESC, ms.serwis_id ASC
         FOR UPDATE OF ms
    LOOP
        EXIT WHEN v_brak <= 0;

        v_do_przesuniecia := LEAST(v_brak, v_src.nadmiar);
        IF v_do_przesuniecia <= 0 THEN
            CONTINUE;
        END IF;

        SELECT id
          INTO v_prac_zrodlo_id
          FROM pracownicy
         WHERE serwis_id = v_src.serwis_id
         ORDER BY CASE WHEN stanowisko_id = 2 THEN 0 ELSE 1 END, id
         LIMIT 1;

        IF v_prac_zrodlo_id IS NULL THEN
            SELECT id INTO v_prac_zrodlo_id FROM pracownicy ORDER BY id LIMIT 1;
        END IF;

        UPDATE magazyn_stany
           SET ilosc = ilosc - v_do_przesuniecia
         WHERE serwis_id = v_src.serwis_id
           AND czesc_id = p_czesc_id;

        INSERT INTO przesuniecia_magazynowe (
            serwis_zrodlowy_id,
            serwis_docelowy_id,
            pracownik_wydajacy_id,
            data_wyslania,
            status
        ) VALUES (
            v_src.serwis_id,
            p_serwis_id,
            v_prac_zrodlo_id,
            CURRENT_TIMESTAMP,
            'w_drodze'
        )
        RETURNING id INTO v_mm_id;

        INSERT INTO przesuniecia_magazynowe_pozycje (przesuniecie_id, czesc_id, ilosc)
        VALUES (v_mm_id, p_czesc_id, v_do_przesuniecia);

        v_brak := v_brak - v_do_przesuniecia;
    END LOOP;

    -- 2) Jeśli po przejrzeniu całej sieci nadal brakuje ilości -> zamów wyłącznie pozostałe v_brak
    IF v_brak > 0 THEN
        SELECT cd.dostawca_id, cd.cena_zakupu_netto
          INTO v_dostawca_id, v_cena_zakupu
          FROM czesci_dostawcy cd
         WHERE cd.czesc_id = p_czesc_id
         ORDER BY cd.cena_zakupu_netto ASC, cd.czas_dostawy_dni ASC, cd.dostawca_id ASC
         LIMIT 1;

        IF NOT FOUND THEN
            SELECT id
              INTO v_dostawca_id
              FROM dostawcy
             ORDER BY id
             LIMIT 1;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'Brak zdefiniowanych dostawców w bazie danych — nie można utworzyć zamówienia zewnętrznego.';
            END IF;

            SELECT cena_sprzedazy_brutto
              INTO v_cena_sprzedazy
              FROM czesci
             WHERE id = p_czesc_id;

            v_cena_zakupu := ROUND(COALESCE(v_cena_sprzedazy, 0) * 0.70, 2);
        END IF;

        INSERT INTO dostawy (
            dostawca_id,
            serwis_id,
            nr_faktury_dostawcy,
            data_zamowienia,
            status
        ) VALUES (
            v_dostawca_id,
            p_serwis_id,
            'AUTO-MIN-S' || p_serwis_id,
            CURRENT_TIMESTAMP,
            'zamowione'
        )
        RETURNING id INTO v_dostawa_id;

        INSERT INTO dostawy_pozycje (
            dostawa_id,
            czesc_id,
            ilosc_zamowiona,
            ilosc_przyjeta,
            cena_zakupu_netto
        ) VALUES (
            v_dostawa_id,
            p_czesc_id,
            v_brak,
            0.000,
            v_cena_zakupu
        );
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION fn_trg_auto_uzupelnij_minimum()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM fn_uzupelnij_do_minimum(NEW.serwis_id, NEW.czesc_id);
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_auto_uzupelnij_minimum ON magazyn_stany;
CREATE TRIGGER trg_auto_uzupelnij_minimum
AFTER INSERT OR UPDATE OF ilosc, stan_minimalny ON magazyn_stany
FOR EACH ROW
WHEN (NEW.ilosc < NEW.stan_minimalny)
EXECUTE FUNCTION fn_trg_auto_uzupelnij_minimum();

-- 9.13. Zanonimizowana historia serwisowa VIN (wyłącznie na podstawie tabeli zlecenia)
CREATE OR REPLACE FUNCTION fn_klient_moze_widziec_zlecenie(
    p_klient_id BIGINT,
    p_zlecenie_id BIGINT
)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
AS $$
    SELECT EXISTS (
        SELECT 1
          FROM zlecenia z
         WHERE z.id = p_zlecenie_id
           AND (
               -- 1) Własne zlecenie klienta (pełny wgląd i kontrola procesu)
               z.klient_id = p_klient_id
               -- 2) Zanonimizowana historia pojazdu (ten sam VIN):
               --    zakończone naprawy ('wydane') wyłącznie do momentu
               --    najnowszej nieanulowanej naprawy zleconej przez tego klienta
               OR (
                   z.status = 'wydane'
                   AND EXISTS (
                       SELECT 1
                         FROM zlecenia z_own
                        WHERE z_own.pojazd_id = z.pojazd_id
                          AND z_own.klient_id = p_klient_id
                          AND z_own.status <> 'anulowane'
                          AND (z.data_przyjecia, z.id) <= (z_own.data_przyjecia, z_own.id)
                   )
               )
           )
    );
$$;

-- 9.14. Synchronizacja biblioteki części między wszystkimi magazynami (domyślne min. = 0)
CREATE OR REPLACE FUNCTION fn_trg_sync_nowa_czesc_magazyny()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO magazyn_stany (serwis_id, czesc_id, ilosc, stan_minimalny)
    SELECT s.id, NEW.id, 0.000, 0.000
      FROM serwisy s
    ON CONFLICT (serwis_id, czesc_id) DO NOTHING;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_sync_nowa_czesc_magazyny ON czesci;
CREATE TRIGGER trg_sync_nowa_czesc_magazyny
AFTER INSERT ON czesci
FOR EACH ROW
EXECUTE FUNCTION fn_trg_sync_nowa_czesc_magazyny();

CREATE OR REPLACE FUNCTION fn_trg_sync_nowy_serwis_magazyny()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO magazyn_stany (serwis_id, czesc_id, ilosc, stan_minimalny)
    SELECT NEW.id, c.id, 0.000, 0.000
      FROM czesci c
    ON CONFLICT (serwis_id, czesc_id) DO NOTHING;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_sync_nowy_serwis_magazyny ON serwisy;
CREATE TRIGGER trg_sync_nowy_serwis_magazyny
AFTER INSERT ON serwisy
FOR EACH ROW
EXECUTE FUNCTION fn_trg_sync_nowy_serwis_magazyny();

-- Inicjalna synchronizacja katalogu części między filiami i wyrównanie stanów seedowych poniżej minimum
DO $$
DECLARE
    v_row RECORD;
BEGIN
    INSERT INTO magazyn_stany (serwis_id, czesc_id, ilosc, stan_minimalny)
    SELECT s.id, c.id, 0.000, 0.000
      FROM serwisy s
     CROSS JOIN czesci c
    ON CONFLICT (serwis_id, czesc_id) DO NOTHING;

    FOR v_row IN
        SELECT serwis_id, czesc_id
          FROM magazyn_stany
         WHERE ilosc < stan_minimalny
         ORDER BY serwis_id, czesc_id
    LOOP
        PERFORM fn_uzupelnij_do_minimum(v_row.serwis_id, v_row.czesc_id);
    END LOOP;
END;
$$;
