from app.extensions import db


class Dostawca(db.Model):
    __tablename__ = "dostawcy"

    id = db.Column(db.BigInteger, primary_key=True)
    nazwa = db.Column(db.String(100), nullable=False)
    nip = db.Column(db.String(15), unique=True, nullable=False)
    telefon = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(100))
    termin_platnosci_dni = db.Column(db.Integer, server_default="14")

    dostawy = db.relationship("Dostawa", back_populates="dostawca")


class Dostawa(db.Model):
    __tablename__ = "dostawy"

    id = db.Column(db.BigInteger, primary_key=True)
    dostawca_id = db.Column(db.BigInteger, db.ForeignKey("dostawcy.id"), nullable=False)
    serwis_id = db.Column(db.BigInteger, db.ForeignKey("serwisy.id"), nullable=False)
    nr_faktury_dostawcy = db.Column(db.String(50))
    data_zamowienia = db.Column(db.DateTime, nullable=False, server_default=db.FetchedValue())
    data_przyjecia = db.Column(db.DateTime)
    status = db.Column(db.String(30), nullable=False, server_default="zamowione")

    dostawca = db.relationship("Dostawca", back_populates="dostawy")
    serwis = db.relationship("Serwis", back_populates="dostawy")
    pozycje = db.relationship(
        "DostawaPozycja",
        back_populates="dostawa",
        cascade="all, delete-orphan",
        order_by="DostawaPozycja.id",
    )


class DostawaPozycja(db.Model):
    __tablename__ = "dostawy_pozycje"

    id = db.Column(db.BigInteger, primary_key=True)
    dostawa_id = db.Column(db.BigInteger, db.ForeignKey("dostawy.id"), nullable=False)
    czesc_id = db.Column(db.BigInteger, db.ForeignKey("czesci.id"), nullable=False)
    ilosc_zamowiona = db.Column(db.Numeric(10, 3), nullable=False)
    ilosc_przyjeta = db.Column(db.Numeric(10, 3), nullable=False, server_default="0")
    cena_zakupu_netto = db.Column(db.Numeric(8, 2), nullable=False)

    dostawa = db.relationship("Dostawa", back_populates="pozycje")
    czesc = db.relationship("Czesc")


class PrzesuniecieMagazynowe(db.Model):
    __tablename__ = "przesuniecia_magazynowe"

    id = db.Column(db.BigInteger, primary_key=True)
    serwis_zrodlowy_id = db.Column(db.BigInteger, db.ForeignKey("serwisy.id"), nullable=False)
    serwis_docelowy_id = db.Column(db.BigInteger, db.ForeignKey("serwisy.id"), nullable=False)
    pracownik_wydajacy_id = db.Column(db.BigInteger, db.ForeignKey("pracownicy.id"), nullable=False)
    pracownik_odbierajacy_id = db.Column(db.BigInteger, db.ForeignKey("pracownicy.id"))
    data_wyslania = db.Column(db.DateTime, nullable=False, server_default=db.FetchedValue())
    data_odebrania = db.Column(db.DateTime)
    status = db.Column(db.String(30), nullable=False, server_default="w_drodze")

    serwis_zrodlowy = db.relationship("Serwis", foreign_keys=[serwis_zrodlowy_id])
    serwis_docelowy = db.relationship("Serwis", foreign_keys=[serwis_docelowy_id])
    pracownik_wydajacy = db.relationship("Pracownik", foreign_keys=[pracownik_wydajacy_id])
    pracownik_odbierajacy = db.relationship("Pracownik", foreign_keys=[pracownik_odbierajacy_id])
    pozycje = db.relationship(
        "PrzesuniecieMagazynowePozycja",
        back_populates="przesuniecie",
        cascade="all, delete-orphan",
        order_by="PrzesuniecieMagazynowePozycja.id",
    )


class PrzesuniecieMagazynowePozycja(db.Model):
    __tablename__ = "przesuniecia_magazynowe_pozycje"

    id = db.Column(db.BigInteger, primary_key=True)
    przesuniecie_id = db.Column(
        db.BigInteger, db.ForeignKey("przesuniecia_magazynowe.id"), nullable=False
    )
    czesc_id = db.Column(db.BigInteger, db.ForeignKey("czesci.id"), nullable=False)
    ilosc = db.Column(db.Numeric(10, 3), nullable=False)

    przesuniecie = db.relationship("PrzesuniecieMagazynowe", back_populates="pozycje")
    czesc = db.relationship("Czesc")
