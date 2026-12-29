from app.extensions import db


class KategoriaCzesci(db.Model):
    __tablename__ = "kategorie_czesci"

    id = db.Column(db.BigInteger, primary_key=True)
    nazwa = db.Column(db.String(50), nullable=False)

    czesci = db.relationship("Czesc", back_populates="kategoria")


class Czesc(db.Model):
    __tablename__ = "czesci"

    id = db.Column(db.BigInteger, primary_key=True)
    kategoria_id = db.Column(db.BigInteger, db.ForeignKey("kategorie_czesci.id"), nullable=False)
    kod_producenta = db.Column(db.String(50), nullable=False)
    kod_oem = db.Column(db.String(50))
    nazwa = db.Column(db.String(100), nullable=False)
    jednostka_miary = db.Column(db.String(10), server_default="szt")
    cena_sprzedazy_brutto = db.Column(db.Numeric(8, 2), nullable=False)

    kategoria = db.relationship("KategoriaCzesci", back_populates="czesci")
    stany = db.relationship("MagazynStan", back_populates="czesc")
    uzycia_w_zleceniach = db.relationship("ZlecenieUzytaCzesc", back_populates="czesc")
    kompatybilne_pojazdy = db.relationship(
        "CzescKompatybilnosc",
        back_populates="czesc",
        cascade="all, delete-orphan",
        order_by="CzescKompatybilnosc.marka, CzescKompatybilnosc.model",
    )
    dostawcy_czesci = db.relationship(
        "CzescDostawca",
        back_populates="czesc",
        cascade="all, delete-orphan",
        order_by="CzescDostawca.cena_zakupu_netto",
    )


class CzescKompatybilnosc(db.Model):
    __tablename__ = "czesci_kompatybilnosc"

    id = db.Column(db.BigInteger, primary_key=True)
    czesc_id = db.Column(db.BigInteger, db.ForeignKey("czesci.id"), nullable=False)
    marka = db.Column(db.String(50), nullable=False)
    model = db.Column(db.String(50), nullable=False)
    rok_od = db.Column(db.Integer)
    rok_do = db.Column(db.Integer)
    kod_silnika = db.Column(db.String(20))
    pojemnosc_cm3 = db.Column(db.Integer)

    czesc = db.relationship("Czesc", back_populates="kompatybilne_pojazdy")

    @property
    def etykieta(self) -> str:
        szczegoly = []
        if self.rok_od or self.rok_do:
            szczegoly.append(f"{self.rok_od or '...'}–{self.rok_do or '...'}")
        if self.kod_silnika:
            szczegoly.append(f"silnik {self.kod_silnika}")
        if self.pojemnosc_cm3:
            szczegoly.append(f"{self.pojemnosc_cm3} cm³")
        base = f"{self.marka} {self.model}"
        if szczegoly:
            return f"{base} ({', '.join(szczegoly)})"
        return base


class CzescDostawca(db.Model):
    __tablename__ = "czesci_dostawcy"

    czesc_id = db.Column(db.BigInteger, db.ForeignKey("czesci.id"), primary_key=True)
    dostawca_id = db.Column(db.BigInteger, db.ForeignKey("dostawcy.id"), primary_key=True)
    cena_zakupu_netto = db.Column(db.Numeric(8, 2), nullable=False)
    czas_dostawy_dni = db.Column(db.Integer, nullable=False, server_default="2")

    czesc = db.relationship("Czesc", back_populates="dostawcy_czesci")
    dostawca = db.relationship("Dostawca")


class MagazynStan(db.Model):
    __tablename__ = "magazyn_stany"

    serwis_id = db.Column(db.BigInteger, db.ForeignKey("serwisy.id"), primary_key=True)
    czesc_id = db.Column(db.BigInteger, db.ForeignKey("czesci.id"), primary_key=True)
    ilosc = db.Column(db.Numeric(10, 3), nullable=False, server_default="0")
    stan_minimalny = db.Column(db.Numeric(10, 3), nullable=False, server_default="1")

    serwis = db.relationship("Serwis", back_populates="stany_magazynowe")
    czesc = db.relationship("Czesc", back_populates="stany")
