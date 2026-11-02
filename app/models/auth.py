from app.extensions import db

class Uzytkownik(db.Model):
    __tablename__ = "uzytkownicy"

    id = db.Column(db.BigInteger, primary_key=True)
    login = db.Column(db.String(100), unique=True, nullable=False)
    haslo_hash = db.Column(db.String(255), nullable=False)
    rola = db.Column(db.String(20), nullable=False)
    klient_id = db.Column(db.BigInteger, db.ForeignKey("klienci.id"), nullable=True)
    pracownik_id = db.Column(db.BigInteger, nullable=True)
    aktywny = db.Column(db.Boolean, nullable=False, server_default=db.FetchedValue())
