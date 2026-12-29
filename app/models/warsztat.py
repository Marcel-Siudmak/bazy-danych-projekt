from app.extensions import db


class UslugaKatalog(db.Model):
    __tablename__ = "uslugi_katalog"

    id = db.Column(db.BigInteger, primary_key=True)
    nazwa = db.Column(db.String(100), nullable=False)
    cena_bazowa_robocizny = db.Column(db.Numeric(8, 2), nullable=False)
    domyslny_czas_rbg = db.Column(db.Numeric(4, 2))

    pozycje_zlecen = db.relationship("ZleceniePozycjaUslugi", back_populates="usluga")


class Zlecenie(db.Model):
    __tablename__ = "zlecenia"

    id = db.Column(db.BigInteger, primary_key=True)
    pojazd_id = db.Column(db.BigInteger, db.ForeignKey("pojazdy.id"), nullable=False)
    klient_id = db.Column(db.BigInteger, db.ForeignKey("klienci.id"), nullable=False)
    serwis_id = db.Column(db.BigInteger, db.ForeignKey("serwisy.id"), nullable=False)
    doradca_id = db.Column(db.BigInteger, db.ForeignKey("pracownicy.id"), nullable=False)
    data_przyjecia = db.Column(db.DateTime, nullable=False, server_default=db.FetchedValue())
    data_zakonczenia = db.Column(db.DateTime)
    przebieg_przy_przyjeciu = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(30), nullable=False, server_default="przyjete")
    kosztorys_zatwierdzony = db.Column(db.Boolean, nullable=False, server_default="false")
    opis_usterki = db.Column(db.Text)

    pojazd = db.relationship("Pojazd", back_populates="zlecenia")
    klient = db.relationship("Klient", back_populates="zlecenia")
    serwis = db.relationship("Serwis", back_populates="zlecenia")
    doradca = db.relationship(
        "Pracownik", back_populates="zlecenia_doradca", foreign_keys=[doradca_id]
    )
    pozycje_uslug = db.relationship(
        "ZleceniePozycjaUslugi",
        back_populates="zlecenie",
        cascade="all, delete-orphan",
        order_by="ZleceniePozycjaUslugi.id",
    )
    uzyte_czesci = db.relationship(
        "ZlecenieUzytaCzesc",
        back_populates="zlecenie",
        cascade="all, delete-orphan",
        order_by="ZlecenieUzytaCzesc.id",
    )


class ZleceniePozycjaUslugi(db.Model):
    __tablename__ = "zlecenia_pozycje_uslug"

    id = db.Column(db.BigInteger, primary_key=True)
    zlecenie_id = db.Column(db.BigInteger, db.ForeignKey("zlecenia.id"), nullable=False)
    usluga_id = db.Column(db.BigInteger, db.ForeignKey("uslugi_katalog.id"), nullable=False)
    mechanik_id = db.Column(db.BigInteger, db.ForeignKey("pracownicy.id"))
    zastosowana_cena_robocizny = db.Column(db.Numeric(8, 2), nullable=False)
    planowane_rbg = db.Column(db.Numeric(4, 2), nullable=False, server_default="1.00")
    przepracowane_rbg = db.Column(db.Numeric(4, 2), nullable=False, server_default="0.00")
    wykonana = db.Column(db.Boolean, nullable=False, server_default="false")
    zatwierdzona = db.Column(db.Boolean, nullable=False, server_default="false")

    zlecenie = db.relationship("Zlecenie", back_populates="pozycje_uslug")
    usluga = db.relationship("UslugaKatalog", back_populates="pozycje_zlecen")
    mechanik = db.relationship(
        "Pracownik", back_populates="uslugi_wykonane", foreign_keys=[mechanik_id]
    )


class ZlecenieUzytaCzesc(db.Model):
    __tablename__ = "zlecenia_uzyte_czesci"

    id = db.Column(db.BigInteger, primary_key=True)
    zlecenie_id = db.Column(db.BigInteger, db.ForeignKey("zlecenia.id"), nullable=False)
    czesc_id = db.Column(db.BigInteger, db.ForeignKey("czesci.id"), nullable=False)
    ilosc = db.Column(db.Numeric(10, 3), nullable=False)
    cena_sprzedazy_jednostkowa = db.Column(db.Numeric(8, 2), nullable=False)
    status = db.Column(db.String(30), nullable=False, server_default="planowana")
    zatwierdzona = db.Column(db.Boolean, nullable=False, server_default="false")
    przesuniecie_id = db.Column(
        db.BigInteger, db.ForeignKey("przesuniecia_magazynowe.id"), nullable=True
    )
    dostawa_id = db.Column(db.BigInteger, db.ForeignKey("dostawy.id"), nullable=True)

    zlecenie = db.relationship("Zlecenie", back_populates="uzyte_czesci")
    czesc = db.relationship("Czesc", back_populates="uzycia_w_zleceniach")
    przesuniecie = db.relationship("PrzesuniecieMagazynowe")
    dostawa = db.relationship("Dostawa")
