-- ============================================================================
-- PROJEKT: SYSTEM ZARZĄDZANIA SIECIĄ SERWISÓW SAMOCHODOWYCH
-- PLIK INICJALIZACYJNY BAZY DANYCH (DDL + INDEKSY + SEED)
-- ============================================================================

-- Włączenie rozszerzenia dla case-insensitive text (opcjonalne, przydatne pod loginy)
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
    imie VARCHAR(50) NOT NULL,
    nazwisko VARCHAR(50) NOT NULL,
    firma_nazwa VARCHAR(100),
    nip VARCHAR(15),
    telefon VARCHAR(20) NOT NULL,
    email VARCHAR(100)
);

CREATE TABLE pojazdy (
    id BIGSERIAL PRIMARY KEY,
    klient_id BIGINT NOT NULL,
    vin VARCHAR(17) UNIQUE NOT NULL,
    nr_rejestracyjny VARCHAR(10) NOT NULL,
    marka VARCHAR(50) NOT NULL,
    model VARCHAR(50) NOT NULL,
    rok_produkcji INT NOT NULL,
    kod_silnika VARCHAR(20),
    pojemnosc_cm3 INT,
    FOREIGN KEY (klient_id) REFERENCES klienci(id) ON DELETE CASCADE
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
    data_przyjecia TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    data_zakonczenia TIMESTAMP,
    przebieg_przy_przyjeciu INT NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'przyjete' 
        CHECK (status IN ('przyjete', 'w_trakcie', 'oczekuje_na_czesci', 'gotowe', 'wydane', 'anulowane')),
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
    przepracowane_rbg NUMERIC(4, 2) NOT NULL,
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
    stan_minimalny NUMERIC(10, 3) NOT NULL DEFAULT 1,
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

-- ============================================================================
-- 7. INDEKSY DLA KLUCZY OBCYCH (OPTYMALIZACJA ZAPYTAŃ JOIN)
-- ============================================================================

CREATE INDEX idx_pracownicy_serwis ON pracownicy(serwis_id);
CREATE INDEX idx_pracownicy_stanowisko ON pracownicy(stanowisko_id);
CREATE INDEX idx_pojazdy_klient ON pojazdy(klient_id);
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
CREATE INDEX idx_dostawy_dostawca ON dostawy(dostawca_id);
CREATE INDEX idx_dostawy_serwis ON dostawy(serwis_id);
CREATE INDEX idx_dostawy_pozycje_dostawa ON dostawy_pozycje(dostawa_id);
CREATE INDEX idx_dostawy_pozycje_czesc ON dostawy_pozycje(czesc_id);
CREATE INDEX idx_przesuniecia_zrodlo ON przesuniecia_magazynowe(serwis_zrodlowy_id);
CREATE INDEX idx_przesuniecia_cel ON przesuniecia_magazynowe(serwis_docelowy_id);
CREATE INDEX idx_przesuniecia_pozycje_przesuniecie ON przesuniecia_magazynowe_pozycje(przesuniecie_id);
CREATE INDEX idx_przesuniecia_pozycje_czesc ON przesuniecia_magazynowe_pozycje(czesc_id);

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
(4, 'Mechanik / Diagnosta', 'Wykonywanie napraw warsztatowych, wpisywanie RBG');
ALTER SEQUENCE stanowiska_id_seq RESTART WITH 5;

-- 8.3. Pracownicy
INSERT INTO pracownicy (id, serwis_id, stanowisko_id, imie, nazwisko, telefon, email, stawka_godzinowa) VALUES
(1, 1, 2, 'Tomasz', 'Zarządca', '601 111 222', 'kierownik@serwis.pl', 75.00),
(2, 1, 3, 'Kamil', 'Doradzki', '602 222 333', 'doradca@serwis.pl', 55.00),
(3, 1, 4, 'Paweł', 'Klucz', '603 333 444', 'mechanik@serwis.pl', 48.00);
ALTER SEQUENCE pracownicy_id_seq RESTART WITH 4;

-- 8.4. Klienci
INSERT INTO klienci (id, imie, nazwisko, firma_nazwa, nip, telefon, email) VALUES
(1, 'Jan', 'Kowalski', NULL, NULL, '501 999 888', 'jan.kowalski@gmail.com'),
(2, 'Marek', 'Nowak', 'Nowak Transport Sp. z o.o.', '8981234567', '502 777 666', 'biuro@nowaktransport.pl');
ALTER SEQUENCE klienci_id_seq RESTART WITH 3;

-- 8.5. Pojazdy klientów
INSERT INTO pojazdy (id, klient_id, vin, nr_rejestracyjny, marka, model, rok_produkcji, kod_silnika, pojemnosc_cm3) VALUES
(1, 1, 'WAUZZZ8E12A098765', 'DW 1234A', 'Audi', 'A4 B6', 2002, 'ALT', 1984),
(2, 2, 'WVWZZZ3CZ8E112233', 'DW 9988X', 'Volkswagen', 'Passat B6', 2008, 'BMP', 1968);
ALTER SEQUENCE pojazdy_id_seq RESTART WITH 3;

-- 8.6. Użytkownicy do logowania we Flask-Login (Wszystkie konta z Twoim hasłem)
-- Hash dostarczony: scrypt:32768:8:1$pMA8DQhJA2pSSaw6$e5c9c88976a7ce91edcf61d69754c6b813e8cc978f6e63d1aeafa6ef8b796008fa458bcec5d7223691dd90cf614cd69b5128260da0988fc8f7a591e269c9dd40
INSERT INTO uzytkownicy (id, login, haslo_hash, rola, klient_id, pracownik_id, aktywny) VALUES
(1, 'admin', 'scrypt:32768:8:1$pMA8DQhJA2pSSaw6$e5c9c88976a7ce91edcf61d69754c6b813e8cc978f6e63d1aeafa6ef8b796008fa458bcec5d7223691dd90cf614cd69b5128260da0988fc8f7a591e269c9dd40', 'admin', NULL, NULL, TRUE),
(2, 'kierownik', 'scrypt:32768:8:1$pMA8DQhJA2pSSaw6$e5c9c88976a7ce91edcf61d69754c6b813e8cc978f6e63d1aeafa6ef8b796008fa458bcec5d7223691dd90cf614cd69b5128260da0988fc8f7a591e269c9dd40', 'pracownik', NULL, 1, TRUE),
(3, 'doradca', 'scrypt:32768:8:1$pMA8DQhJA2pSSaw6$e5c9c88976a7ce91edcf61d69754c6b813e8cc978f6e63d1aeafa6ef8b796008fa458bcec5d7223691dd90cf614cd69b5128260da0988fc8f7a591e269c9dd40', 'pracownik', NULL, 2, TRUE),
(4, 'mechanik', 'scrypt:32768:8:1$pMA8DQhJA2pSSaw6$e5c9c88976a7ce91edcf61d69754c6b813e8cc978f6e63d1aeafa6ef8b796008fa458bcec5d7223691dd90cf614cd69b5128260da0988fc8f7a591e269c9dd40', 'pracownik', NULL, 3, TRUE),
(5, 'klient', 'scrypt:32768:8:1$pMA8DQhJA2pSSaw6$e5c9c88976a7ce91edcf61d69754c6b813e8cc978f6e63d1aeafa6ef8b796008fa458bcec5d7223691dd90cf614cd69b5128260da0988fc8f7a591e269c9dd40', 'klient', 1, NULL, TRUE);
ALTER SEQUENCE uzytkownicy_id_seq RESTART WITH 6;

-- 8.7. Katalog usług
INSERT INTO uslugi_katalog (id, nazwa, cena_bazowa_robocizny, domyslny_czas_rbg) VALUES
(1, 'Wymiana oleju silnikowego i filtra oleju', 120.00, 0.75),
(2, 'Wymiana tarcz i klocków hamulcowych (oś przednia)', 200.00, 1.50),
(3, 'Komputerowa diagnostyka układu wtryskowego i zapłonu', 150.00, 1.00),
(4, 'Serwis układu klimatyzacji z odgrzybianiem', 180.00, 1.00);
ALTER SEQUENCE uslugi_katalog_id_seq RESTART WITH 5;

-- 8.8. Kategorie części i kartoteka towarowa
INSERT INTO kategorie_czesci (id, nazwa) VALUES
(1, 'Filtry'),
(2, 'Układ hamulcowy'),
(3, 'Płyny i oleje eksploatacyjne');
ALTER SEQUENCE kategorie_czesci_id_seq RESTART WITH 4;

INSERT INTO czesci (id, kategoria_id, kod_producenta, kod_oem, nazwa, jednostka_miary, cena_sprzedazy_brutto) VALUES
(1, 1, 'HU 719/7 x', '06D 115 562', 'Filtr oleju MANN-FILTER', 'szt', 45.00),
(2, 2, 'P 85 020', '8E0 698 151 J', 'Klocki hamulcowe przednie Brembo', 'kpl', 185.00),
(3, 3, 'EDGE 5W-40 4L', NULL, 'Olej silnikowy Castrol EDGE Titanium 5W-40 4L', 'szt', 160.00);
ALTER SEQUENCE czesci_id_seq RESTART WITH 4;

-- 8.9. Stany magazynowe w filiach
INSERT INTO magazyn_stany (serwis_id, czesc_id, ilosc, stan_minimalny) VALUES
(1, 1, 15.000, 3.000),
(1, 2, 8.000, 2.000),
(1, 3, 20.000, 5.000),
(2, 1, 4.000, 2.000);

-- 8.10. Dostawcy
INSERT INTO dostawcy (id, nazwa, nip, telefon, email, termin_platnosci_dni) VALUES
(1, 'Inter Cars S.A. Filia Wrocław', '1181452946', '71 780 00 00', 'wroclaw@intercars.eu', 30),
(2, 'Auto Partner S.A.', '6342721865', '71 390 00 00', 'sprzedaz@autopartner.com', 14);
ALTER SEQUENCE dostawcy_id_seq RESTART WITH 3;

-- 8.11. Przykładowe aktywne zlecenie
INSERT INTO zlecenia (id, pojazd_id, klient_id, serwis_id, doradca_id, data_przyjecia, przebieg_przy_przyjeciu, status, opis_usterki) VALUES
(1, 1, 1, 1, 2, CURRENT_TIMESTAMP - INTERVAL '2 days', 215400, 'w_trakcie', 'Okresowa wymiana oleju, kontrola bicia na kierownicy przy hamowaniu');
ALTER SEQUENCE zlecenia_id_seq RESTART WITH 2;

INSERT INTO zlecenia_pozycje_uslug (zlecenie_id, usluga_id, mechanik_id, zastosowana_cena_robocizny, przepracowane_rbg) VALUES
(1, 1, 3, 120.00, 0.75),
(1, 3, 3, 150.00, 0.50);

INSERT INTO zlecenia_uzyte_czesci (zlecenie_id, czesc_id, ilosc, cena_sprzedazy_jednostkowa) VALUES
(1, 1, 1.000, 45.00),
(1, 3, 1.000, 160.00);
