from decimal import Decimal
from pathlib import Path
import unittest

import psycopg
from sqlalchemy import text

from app import create_app
from app.extensions import db

INIT_SQL_PATH = Path(__file__).resolve().parents[1] / "sql" / "init.sql"


def reset_database(app) -> None:
    """Czyści schemat public i ładuje od nowa pełny sql/init.sql."""
    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    raw_uri = uri.replace("postgresql+psycopg://", "postgresql://", 1)
    init_sql = INIT_SQL_PATH.read_text(encoding="utf-8")

    with app.app_context():
        db.session.remove()
        db.engine.dispose()

    with psycopg.connect(raw_uri, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE;")
        conn.execute("CREATE SCHEMA public;")
        conn.execute(init_sql)


class PipelineTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.app.config["TESTING"] = True

    def setUp(self) -> None:
        reset_database(self.app)

    def client_for(self, identyfikator: str, haslo: str = "haslo123"):
        client = self.app.test_client()
        r1 = client.post(
            "/login",
            data={"krok": "identyfikator", "identyfikator": identyfikator},
            follow_redirects=False,
        )
        self.assertEqual(r1.status_code, 302, f"Krok identyfikator nie powiódł się dla '{identyfikator}'")
        r2 = client.post(
            "/login",
            data={"krok": "haslo", "haslo": haslo},
            follow_redirects=False,
        )
        self.assertEqual(r2.status_code, 302, f"Krok hasło nie powiódł się dla '{identyfikator}'")
        with client.session_transaction() as sess:
            self.assertIn("_user_id", sess, f"Nie zalogowano użytkownika '{identyfikator}'")
        return client

    def aktywuj_klienta_przez_telefon(
        self,
        telefon: str,
        nowy_login: str,
        nowe_haslo: str = "haslo123",
        kod: str = "123456",
    ):
        client = self.app.test_client()
        r1 = client.post(
            "/login",
            data={"krok": "identyfikator", "identyfikator": telefon},
            follow_redirects=False,
        )
        self.assertEqual(r1.status_code, 302)
        r2 = client.post(
            "/login",
            data={"krok": "kod_sms", "kod": kod},
            follow_redirects=False,
        )
        self.assertEqual(r2.status_code, 302)
        r3 = client.post(
            "/login",
            data={"krok": "ustaw_konto", "nowy_login": nowy_login, "nowe_haslo": nowe_haslo},
            follow_redirects=False,
        )
        self.assertEqual(r3.status_code, 302)
        with client.session_transaction() as sess:
            self.assertIn("_user_id", sess, f"Aktywacja przez telefon '{telefon}' nie zalogowała klienta")
        return client

    def query_one(self, sql: str, params: dict | None = None):
        with self.app.app_context():
            row = db.session.execute(text(sql), params or {}).first()
            db.session.rollback()
            return row

    def query_all(self, sql: str, params: dict | None = None):
        with self.app.app_context():
            rows = db.session.execute(text(sql), params or {}).all()
            db.session.rollback()
            return rows

    def exec_sql(self, sql: str, params: dict | None = None) -> None:
        with self.app.app_context():
            db.session.execute(text(sql), params or {})
            db.session.commit()

    def stan_magazynu(self, serwis_id: int, czesc_id: int) -> tuple[Decimal, Decimal] | None:
        row = self.query_one(
            "SELECT ilosc, stan_minimalny FROM magazyn_stany WHERE serwis_id = :s AND czesc_id = :c",
            {"s": serwis_id, "c": czesc_id},
        )
        return (Decimal(row[0]), Decimal(row[1])) if row else None

    def status_zlecenia(self, zlecenie_id: int) -> str:
        row = self.query_one("SELECT status FROM zlecenia WHERE id = :z", {"z": zlecenie_id})
        self.assertIsNotNone(row, f"Brak zlecenia #{zlecenie_id}")
        return row[0]

    def wyodrebnij_id_z_redirectu(self, location: str) -> int:
        # np. /zlecenia/4 -> 4
        return int(location.rstrip("/").split("/")[-1])
