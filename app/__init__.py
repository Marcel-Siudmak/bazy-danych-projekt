import os
from flask import Flask
from app.extensions import db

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

    # Rejestracja Blueprintów
    from app.blueprints.main import main_bp
    from app.blueprints.klienci import klienci_bp
    from app.blueprints.logistyka import logistyka_bp
    from app.blueprints.magazyn import magazyn_bp
    from app.blueprints.organizacja import organizacja_bp
    from app.blueprints.zlecenia import zlecenia_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(klienci_bp, url_prefix="/klienci")
    app.register_blueprint(logistyka_bp, url_prefix="/logistyka")
    app.register_blueprint(magazyn_bp, url_prefix="/magazyn")
    app.register_blueprint(organizacja_bp, url_prefix="/organizacja")
    app.register_blueprint(zlecenia_bp, url_prefix="/zlecenia")

    return app

