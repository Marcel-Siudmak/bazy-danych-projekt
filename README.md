# System Zarządzania Siecią Serwisów Samochodowych

Projekt zespołowy na kurs **Bazy Danych**. Aplikacja służy do zarządzania wielooddziałową siecią warsztatów samochodowych — kładzie nacisk na relacyjny model danych, spójność transakcyjną (ACID), programowalne obiekty PostgreSQL (`VIEW`, `TRIGGER`, `PROCEDURE`/`FUNCTION`) oraz kontrolę dostępu opartą na rolach (RBAC). Interfejs użytkownika to lekki, serwerowo renderowany HTML (Jinja2) służący do wygodnego testowania i prezentacji logiki bazodanowej.

---

## Stack technologiczny

- **Baza danych:** PostgreSQL 16 (schemat DDL, indeksy, widoki, wyzwalacze, procedury i dane testowe w `sql/init.sql`)
- **Backend:** Python + Flask + Flask-SQLAlchemy (ORM) + `psycopg` (v3)
- **Uwierzytelnianie:** Flask-Login (`uzytkownicy` z podziałem na role i stanowiska)
- **Frontend (testowy):** Szablony Jinja2 (Server-Side Rendering, klasyczne formularze HTML, bez osobnego REST API / SPA)
- **Środowisko:** Docker + Docker Compose + `uv`

---

## Szybki start (Docker)

Uruchomienie bazy danych oraz aplikacji webowej:

```bash
docker compose up --build
```

Aplikacja będzie dostępna pod adresem `http://localhost:5001` (port hosta można zmienić zmienną `APP_PORT` w pliku `.env` na wzór `.env.example`).

> **Ważne przy zmianach w `sql/init.sql`:** PostgreSQL wykonuje skrypty z `/docker-entrypoint-initdb.d` tylko przy pierwszym tworzeniu wolumenu. Po każdej modyfikacji pliku `sql/init.sql` zresetuj bazę komendą:
> ```bash
> docker compose down -v && docker compose up --build
> ```

---

## Główna koncepcja działania aplikacji

Każda placówka w sieci (`serwisy`) posiada **własnych pracowników**, **własne zlecenia warsztatowe** oraz **osobny magazyn części** (`magazyn_stany`), natomiast cała sieć współdzieli **kartotekę klientów i pojazdów** oraz **globalny katalog części i usług**. Oddziały mogą zamawiać towar od zewnętrznych hurtowni lub przesyłać sobie brakujące części między sobą (przesunięcia międzymagazynowe MM).

```mermaid
flowchart LR
    K["1. Klient i Pojazd (wspólna baza sieci)"] --> Z["2. Zlecenie naprawy (w konkretnej filii)"]
    Z --> U["Dopisanie robocizny (katalog usług + mechanik)"]
    Z --> C["Pobranie części z magazynu filii"]
    M["3. Magazyn filii"] --> C
    D["Dostawa od hurtowni (PZ)"] --> M
    MM["Przesunięcie z innej filii (MM)"] --> M
    Z --> F["4. Rozliczenie i historia pojazdu"]
```

---

## Role użytkowników i organizacja widoków

Nie duplikujemy widoków dla każdej roli osobno. Aplikacja dzieli się na **dwie perspektywy**:

1. **Perspektywa Klienta („Moje Konto”)** — prosty widok tylko do odczytu. Klient widzi wyłącznie swoje samochody, aktualne statusy napraw oraz podsumowanie rachunków. Nie ma dostępu do modułów warsztatowych ani magazynowych.
2. **Perspektywa Warsztatu (Wspólny panel dla Pracowników i Admina)** — pracownicy korzystają ze wspólnych podstron (`/zlecenia`, `/magazyn`, `/klienci` itd.), przy czym aplikacja:
   - **filtruje dane po przypisanej placówce (`serwis_id`)** pracownika (`Admin` widzi całą sieć naraz),
   - **pokazuje lub ukrywa formularze akcji** w zależności od zajmowanego stanowiska.

| Login testowy (`init.sql`) | Rola / Stanowisko | Zakres danych | Uprawnienia w aplikacji |
| :--- | :--- | :--- | :--- |
| `klient` | Klient | Tylko własne (`klient_id`) | Podgląd własnych aut, historii napraw, statusów i kwot do zapłaty (tylko odczyt). |
| `mechanik` | Pracownik — Mechanik | Swoja filia (`serwis_id`) | Podgląd zleceń filii i stanów magazynowych; dopisywanie wykonanych usług (RBG), pobieranie części do zlecenia, zmiana statusu naprawy (`w_trakcie`, `oczekuje_na_czesci`, `gotowe`). |
| `doradca` | Pracownik — Doradca | Swoja filia (`serwis_id`) | Rejestracja klientów i pojazdów, otwieranie nowych zleceń, podgląd wyceny naprawy, wydawanie aut (`wydane`). |
| `kierownik` | Pracownik — Kierownik | Swoja filia (`serwis_id`) | Uprawnienia doradcy/mechanika w filii + przyjmowanie dostaw od hurtowni, wysyłanie i odbieranie przesunięć MM, zarządzanie kadrą filii i raporty przychodów. |
| `admin` | Administrator | Cała sieć | Pełny dostęp do wszystkich filii, zarządzanie placówkami oraz globalnym katalogiem części i usług. |

*(Wszystkie konta testowe w `sql/init.sql` mają ustawiony ten sam hash hasła testowego).*

---

## Przykładowe przepływy biznesowe

### Przepływ A: Standardowa obsługa naprawy samochodu
1. **Przyjęcie auta (`doradca`):** Klient przyjeżdża samochodem do Serwisu Centralnego. Doradca wyszukuje auto (lub rejestruje nowe), wpisuje przebieg oraz opis usterki i otwiera zlecenie ze statusem `przyjete`.
2. **Naprawa na hali (`mechanik`):** Mechanik otwiera zlecenie, zmienia status na `w_trakcie`, dopisuje usługę z katalogu (np. *Wymiana oleju*, `0.75` RBG) oraz pobiera część (*Filtr oleju — 1 szt.*).
   - **Wyzwalacz w bazie (`TRIGGER`):** PostgreSQL automatycznie weryfikuje stan części w magazynie tej filii i odejmuje `1 szt.` z tabeli `magazyn_stany`. Przy próbie pobrania ponad dostępny stan baza przerywa transakcję (`RAISE EXCEPTION`), a aplikacja wyświetla komunikat o braku towaru.
3. **Zakończenie i wydanie (`mechanik` -> `doradca`):** Mechanik oznacza zlecenie jako `gotowe` (drugi `TRIGGER` automatycznie zapisuje `data_zakonczenia`). Doradca odczytuje gotowe podsumowanie kosztów z widoku SQL (`v_podsumowanie_zlecen`) i przy odbiorze kluczyków ustawia status `wydane`.
4. **Wgląd klienta (`klient`):** Klient loguje się na swoje konto i widzi zakończone zlecenie wraz z wyszczególnionym kosztem robocizny i użytych części.

### Przepływ B: Brak części w oddziale i przesunięcie międzymagazynowe (MM)
1. **Brak towaru w Filii Południe:** Mechanik w Filii nr 2 potrzebuje klocków hamulcowych, ale na stanie jego filii jest `0 kpl.` — próba pobrania zostaje odrzucona przez bazę, więc ustawia status zlecenia na `oczekuje_na_czesci`.
2. **Weryfikacja stanów w sieci:** W zakładce `/magazyn` widać, że Serwis Centralny (Filia nr 1) posiada `8 kpl.` tych klocków na stanie.
3. **Transfer między filiami (`kierownik`):**
   - Kierownik Serwisu Centralnego wystawia w `/logistyka` dokument przesunięcia MM (`2 kpl.` do Filii Południe) -> **procedura SQL** atomowo zdejmuje `2 kpl.` ze stanu Centrali i ustawia status `w_drodze`.
   - Kierownik Filii Południe klika *Potwierdź odbiór* -> **procedura SQL** dopisuje `2 kpl.` do `magazyn_stany` Filii Południe i zmienia status na `odebrane`.
4. **Dokończenie naprawy:** Mechanik w Filii Południe pobiera dostarczone klocki do zlecenia i kończy naprawę.

---

## Logika po stronie PostgreSQL (Wymagania kursowe)

Oprócz tabel, kluczy obcych, więzów `CHECK` oraz indeksów w `sql/init.sql`, baza danych realizuje kluczowe reguły biznesowe za pomocą obiektów programowalnych:

- **Widoki (`VIEW`):**
  - `v_podsumowanie_zlecen` — łączy zlecenia z danymi klienta, pojazdu i placówki oraz wylicza sumę robocizny, sumę części i łączny koszt brutto.
  - `v_alerty_magazynowe` — zwraca listę części w poszczególnych serwisach, których ilość spadła poniżej `stan_minimalny`.
- **Wyzwalacze (`TRIGGER`):**
  - `trg_zuzycie_czesci_magazyn` — pilnuje stanów magazynowych przy dodawaniu/usuwaniu pozycji w `zlecenia_uzyte_czesci` (automatyczny rozchód/zwrot i blokada stanów ujemnych).
  - `trg_auto_data_zakonczenia` — automatycznie uzupełnia `data_zakonczenia` przy przejściu zlecenia w stan `gotowe`/`wydane` oraz blokuje dopisywanie kosztów do zamkniętych zleceń.
- **Procedury i funkcje składowane (`PROCEDURE` / `FUNCTION`):**
  - `sp_przyjmij_dostawe` — atomowe przyjęcie dostawy zewnętrznej na magazyn filii (`UPSERT` do `magazyn_stany` + zmiana statusu dostawy).
  - `sp_wyslij_przesuniecie_mm` / `sp_odbierz_przesuniecie_mm` — transakcyjna obsługa przesunięć towaru między dwoma oddziałami sieci.
  - `fn_raport_przychodow_serwisu` — funkcja tabelaryczna agregująca przychody i liczbę obsłużonych zleceń per placówka w zadanym okresie.

---

## Struktura katalogów

```text
.
├── sql/
│   └── init.sql              # Schemat bazy (DDL), indeksy, widoki, triggery, procedury i seed
├── app/
│   ├── __init__.py           # Application Factory (create_app)
│   ├── extensions.py         # Instancje SQLAlchemy (db) oraz LoginManager
│   ├── models/               # Modele ORM podzielone tematycznie (klienci, warsztat, magazyn, logistyka, organizacja, auth)
│   ├── blueprints/           # Kontrolery i routing poszczególnych modułów
│   └── templates/            # Szablony HTML (Jinja2)
├── docker-compose.yml        # Definicja usług db (Postgres 16) oraz web (Flask)
├── Dockerfile                # Obraz aplikacji Python budowany z użyciem uv
└── pyproject.toml            # Zależności projektu
```

---

## Aktualny stan i plan prac (Checklista)

- [x] Konfiguracja Dockera (`Dockerfile`, `docker-compose.yml`) i szkielet aplikacji Flask (Blueprinty).
- [x] Projekt i implementacja tabel, relacji, więzów integralności, indeksów oraz danych testowych w `sql/init.sql`.
- [x] Połączenie ORM i testowy widok odczytu klientów oraz pojazdów (`/klienci`).
- [x] **Etap 0 (Infrastruktura):** Poprawka `DATABASE_URL` pod sterownik `psycopg` v3 w `docker-compose.yml` + dodanie `flask-login` do `pyproject.toml`.
- [ ] **Etap 1 (Obiekty SQL):** Dopisanie widoków (`VIEW`), wyzwalaczy (`TRIGGER`) i procedur/funkcji (`PROCEDURE`/`FUNCTION`) do `sql/init.sql` + konto pracownika dla drugiej filii do testów MM.
- [ ] **Etap 2 (Modele ORM + Logowanie):** Uzupełnienie modeli SQLAlchemy dla pozostałych modułów oraz wdrożenie logowania i dekoratorów ról (`Flask-Login`).
- [ ] **Etap 3 (Klienci i Organizacja):** Formularze dodawania klientów, pojazdów, pracowników i podgląd struktury sieci.
- [ ] **Etap 4 (Zlecenia i Magazyn — rdzeń):** Otwieranie zleceń, dopisywanie robocizny i części (z obsługą komunikatów błędów z triggerów SQL), zmiana statusów oraz podgląd stanów magazynowych w sieci.
- [ ] **Etap 5 (Logistyka + Dashboard):** Formularze dostaw od hurtowni i przesunięć MM wywołujące procedury składowane, widok Klienta oraz strona główna z raportami SQL.
