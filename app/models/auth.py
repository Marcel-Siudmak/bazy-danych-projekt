from flask_login import UserMixin
from werkzeug.security import check_password_hash

from app.extensions import db


class Uzytkownik(UserMixin, db.Model):
    __tablename__ = "uzytkownicy"

    id = db.Column(db.BigInteger, primary_key=True)
    login = db.Column(db.String(100), unique=True, nullable=False)
    haslo_hash = db.Column(db.String(255), nullable=False)
    rola = db.Column(db.String(20), nullable=False)
    klient_id = db.Column(db.BigInteger, db.ForeignKey("klienci.id"), unique=True, nullable=True)
    pracownik_id = db.Column(db.BigInteger, db.ForeignKey("pracownicy.id"), unique=True, nullable=True)
    aktywny = db.Column(db.Boolean, nullable=False, server_default=db.FetchedValue())
    utworzono_at = db.Column(db.DateTime, nullable=False, server_default=db.FetchedValue())

    klient = db.relationship("Klient", back_populates="uzytkownik")
    pracownik = db.relationship("Pracownik", back_populates="uzytkownik")

    @property
    def is_active(self) -> bool:
        return bool(self.aktywny)

    def sprawdz_haslo(self, haslo: str) -> bool:
        return check_password_hash(self.haslo_hash, haslo)

    @property
    def czy_admin(self) -> bool:
        return self.rola == "admin"

    @property
    def czy_klient(self) -> bool:
        return self.rola == "klient"

    @property
    def czy_pracownik(self) -> bool:
        return self.rola == "pracownik"

    @property
    def stanowisko_id(self) -> int | None:
        if self.pracownik is not None:
            return self.pracownik.stanowisko_id
        return None

    @property
    def czy_kierownik(self) -> bool:
        return self.czy_pracownik and self.stanowisko_id == 2

    @property
    def czy_doradca(self) -> bool:
        return self.czy_pracownik and self.stanowisko_id == 3

    @property
    def czy_mechanik(self) -> bool:
        return self.czy_pracownik and self.stanowisko_id == 4

    @property
    def czy_magazynier(self) -> bool:
        return self.czy_pracownik and self.stanowisko_id == 5

    @property
    def aktywny_serwis_id(self) -> int | None:
        if self.pracownik is not None:
            return self.pracownik.serwis_id
        return None

    @property
    def etykieta_roli(self) -> str:
        if self.czy_admin:
            return "Administrator (cała sieć)"
        if self.czy_klient:
            if self.klient:
                return f"Klient: {self.klient.pelna_nazwa}"
            return "Klient"
        if self.pracownik:
            return f"{self.pracownik.stanowisko.nazwa} — {self.pracownik.serwis.nazwa}"
        return self.rola

    @property
    def moze_przegladac_dashboard(self) -> bool:
        return self.czy_admin or self.czy_kierownik

    @property
    def moze_zarzadzac_klientami(self) -> bool:
        return self.czy_admin or self.czy_kierownik or self.czy_doradca

    @property
    def moze_otwierac_zlecenia(self) -> bool:
        return self.czy_admin or self.czy_kierownik or self.czy_doradca

    @property
    def moze_edytowac_naprawe(self) -> bool:
        return self.czy_admin or self.czy_kierownik or self.czy_mechanik

    @property
    def moze_wydawac_zlecenie(self) -> bool:
        return self.czy_admin or self.czy_kierownik or self.czy_doradca

    @property
    def moze_widziec_finanse_zlecenia(self) -> bool:
        return self.czy_admin or self.czy_kierownik or self.czy_doradca

    @property
    def moze_przegladac_zlecenia(self) -> bool:
        return self.czy_admin or self.czy_kierownik or self.czy_doradca or self.czy_mechanik

    @property
    def moze_zarzadzac_katalogiem(self) -> bool:
        return self.czy_admin

    @property
    def moze_przegladac_stany(self) -> bool:
        return self.czy_admin or self.czy_kierownik or self.czy_magazynier

    @property
    def moze_obslugiwac_logistyke(self) -> bool:
        return self.czy_admin or self.czy_kierownik or self.czy_magazynier

    @property
    def moze_zarzadzac_logistyka(self) -> bool:
        return self.czy_admin or self.czy_kierownik or self.czy_magazynier

    @property
    def moze_zarzadzac_placowkami(self) -> bool:
        return self.czy_admin

    @property
    def moze_zarzadzac_organizacja(self) -> bool:
        return self.czy_admin or self.czy_kierownik
