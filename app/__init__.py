import os

from flask import Flask, render_template

from app.extensions import db, login_manager


def create_app():
    app = Flask(__name__)

    # Konfiguracja
    db_url = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/app_db",
    )
    if db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)

    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key-123")
    app.config["SQLALCHEMY_DATABASE_URI"] = db_url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.json.ensure_ascii = False

    # Inicjalizacja rozszerzeń (baza zainicjalizowana przez init.sql - bez db.create_all())
    db.init_app(app)
    login_manager.init_app(app)

    # Rejestracja wszystkich modeli ORM
    from app import models as _models  # noqa: F401
    from app.models.auth import Uzytkownik

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return None
        return db.session.get(Uzytkownik, uid)

    # Filtry Jinja2 pomocnicze dla statusów
    status_labels = {
        "przyjete": "Przyjęte (diagnoza)",
        "do_akceptacji": "Do akceptacji klienta",
        "w_trakcie": "W trakcie",
        "oczekuje_na_czesci": "Oczekuje na części",
        "gotowe": "Gotowe do odbioru",
        "wydane": "Wydane",
        "anulowane": "Anulowane",
        "planowana": "Planowana",
        "zamowiona_mm": "Zamówiona (MM)",
        "zamowiona_dostawa": "Zamówiona (Dostawa)",
        "pobrana": "Pobrana z magazynu",
        "zamowione": "Zamówione",
        "w_transporcie": "W transporcie",
        "przyjete_czesciowo": "Przyjęte częściowo",
        "przyjete_calkowicie": "Przyjęte całkowicie",
        "w_drodze": "W drodze",
        "odebrane": "Odebrane",
        "odrzucone": "Odrzucone",
    }

    @app.template_filter("status_pl")
    def status_pl(value: str) -> str:
        return status_labels.get(value, value)

    # Rejestracja Blueprintów
    from app.blueprints.auth import auth_bp
    from app.blueprints.klienci import klienci_bp
    from app.blueprints.logistyka import logistyka_bp
    from app.blueprints.magazyn import magazyn_bp
    from app.blueprints.main import main_bp
    from app.blueprints.organizacja import organizacja_bp
    from app.blueprints.zlecenia import zlecenia_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(klienci_bp, url_prefix="/klienci")
    app.register_blueprint(logistyka_bp, url_prefix="/logistyka")
    app.register_blueprint(magazyn_bp, url_prefix="/magazyn")
    app.register_blueprint(organizacja_bp, url_prefix="/organizacja")
    app.register_blueprint(zlecenia_bp, url_prefix="/zlecenia")

    # Obsługa błędów HTTP
    @app.errorhandler(403)
    def forbidden(_err):
        return (
            render_template(
                "error.html",
                kod=403,
                tytul="Brak uprawnień",
                opis="Twoje konto nie posiada uprawnień do wyświetlenia tej strony lub wykonania tej operacji.",
            ),
            403,
        )

    @app.errorhandler(404)
    def not_found(_err):
        return (
            render_template(
                "error.html",
                kod=404,
                tytul="Nie znaleziono strony",
                opis="Szukany zasób lub strona nie istnieje.",
            ),
            404,
        )

    return app
