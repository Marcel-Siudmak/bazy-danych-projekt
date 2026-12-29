from app.extensions import db


class Klient(db.Model):
    __tablename__ = "klienci"

    id = db.Column(db.BigInteger, primary_key=True)
    imie = db.Column(db.String(50), nullable=True)
    nazwisko = db.Column(db.String(50), nullable=True)
    firma_nazwa = db.Column(db.String(100))
    nip = db.Column(db.String(15))
    telefon = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(100))

    zlecenia = db.relationship("Zlecenie", back_populates="klient")
    uzytkownik = db.relationship("Uzytkownik", back_populates="klient", uselist=False)

    @property
    def liczba_pojazdow(self) -> int:
        return len({z.pojazd_id for z in self.zlecenia})

    @property
    def pelna_nazwa(self) -> str:
        osoba = " ".join(part for part in (self.imie, self.nazwisko) if part).strip()
        if osoba and self.firma_nazwa:
            return f"{osoba} ({self.firma_nazwa})"
        return osoba or self.firma_nazwa or f"Klient #{self.id}"


class Pojazd(db.Model):
    __tablename__ = "pojazdy"

    id = db.Column(db.BigInteger, primary_key=True)
    vin = db.Column(db.String(17), unique=True, nullable=False)
    nr_rejestracyjny = db.Column(db.String(10), nullable=False)
    marka = db.Column(db.String(50), nullable=False)
    model = db.Column(db.String(50), nullable=False)
    rok_produkcji = db.Column(db.Integer, nullable=False)
    kod_silnika = db.Column(db.String(20))
    pojemnosc_cm3 = db.Column(db.Integer)

    zlecenia = db.relationship("Zlecenie", back_populates="pojazd")
