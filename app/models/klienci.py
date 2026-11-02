from app.extensions import db

class Klient(db.Model):
    __tablename__ = "klienci"

    id = db.Column(db.BigInteger, primary_key=True)
    imie = db.Column(db.String(50), nullable=False)
    nazwisko = db.Column(db.String(50), nullable=False)
    firma_nazwa = db.Column(db.String(100))
    nip = db.Column(db.String(15))
    telefon = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(100))

    pojazdy = db.relationship("Pojazd", back_populates="klient")


class Pojazd(db.Model):
    __tablename__ = "pojazdy"

    id = db.Column(db.BigInteger, primary_key=True)
    klient_id = db.Column(db.BigInteger, db.ForeignKey("klienci.id"), nullable=False)
    vin = db.Column(db.String(17), unique=True, nullable=False)
    nr_rejestracyjny = db.Column(db.String(10), nullable=False)
    marka = db.Column(db.String(50), nullable=False)
    model = db.Column(db.String(50), nullable=False)
    rok_produkcji = db.Column(db.Integer, nullable=False)
    kod_silnika = db.Column(db.String(20))
    pojemnosc_cm3 = db.Column(db.Integer)

    klient = db.relationship("Klient", back_populates="pojazdy")
