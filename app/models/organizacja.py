from app.extensions import db


class Serwis(db.Model):
    __tablename__ = "serwisy"

    id = db.Column(db.BigInteger, primary_key=True)
    nazwa = db.Column(db.String(100), nullable=False)
    miasto = db.Column(db.String(100), nullable=False)
    adres = db.Column(db.String(150), nullable=False)
    telefon = db.Column(db.String(20), nullable=False)
    nip_filii = db.Column(db.String(15), unique=True)

    pracownicy = db.relationship("Pracownik", back_populates="serwis")
    zlecenia = db.relationship("Zlecenie", back_populates="serwis")
    stany_magazynowe = db.relationship("MagazynStan", back_populates="serwis")
    dostawy = db.relationship("Dostawa", back_populates="serwis")


class Stanowisko(db.Model):
    __tablename__ = "stanowiska"

    id = db.Column(db.BigInteger, primary_key=True)
    nazwa = db.Column(db.String(50), nullable=False)
    opis = db.Column(db.Text)

    pracownicy = db.relationship("Pracownik", back_populates="stanowisko")


class Pracownik(db.Model):
    __tablename__ = "pracownicy"

    id = db.Column(db.BigInteger, primary_key=True)
    serwis_id = db.Column(db.BigInteger, db.ForeignKey("serwisy.id"), nullable=False)
    stanowisko_id = db.Column(db.BigInteger, db.ForeignKey("stanowiska.id"), nullable=False)
    imie = db.Column(db.String(50), nullable=False)
    nazwisko = db.Column(db.String(50), nullable=False)
    telefon = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(100), unique=True)
    stawka_godzinowa = db.Column(db.Numeric(8, 2), nullable=False)

    serwis = db.relationship("Serwis", back_populates="pracownicy")
    stanowisko = db.relationship("Stanowisko", back_populates="pracownicy")
    uzytkownik = db.relationship("Uzytkownik", back_populates="pracownik", uselist=False)
    zlecenia_doradca = db.relationship(
        "Zlecenie", back_populates="doradca", foreign_keys="Zlecenie.doradca_id"
    )
    uslugi_wykonane = db.relationship(
        "ZleceniePozycjaUslugi",
        back_populates="mechanik",
        foreign_keys="ZleceniePozycjaUslugi.mechanik_id",
    )

    @property
    def pelne_imie(self) -> str:
        return f"{self.imie} {self.nazwisko}"
