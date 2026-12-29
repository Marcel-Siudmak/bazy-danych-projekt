from functools import wraps

from flask import abort
from flask_login import current_user, login_required

from app.extensions import db
from app.models.organizacja import Pracownik


def wymaga_pracownika(fn):
    """Dopuszcza wyłącznie zalogowanych pracowników oraz administratora."""

    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.czy_klient:
            abort(403)
        return fn(*args, **kwargs)

    return wrapper


def wymaga_uprawnienia(attr_name: str):
    """Sprawdza wskazane uprawnienie RBAC na obiekcie current_user."""

    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapper(*args, **kwargs):
            if not getattr(current_user, attr_name, False):
                abort(403)
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def wyciagnij_blad_db(exc: Exception) -> str:
    """Wyciąga czytelny polski komunikat błędu z wyjątku PostgreSQL / psycopg v3."""
    orig = getattr(exc, "orig", None)
    if orig is not None:
        sqlstate = getattr(orig, "sqlstate", None)
        diag = getattr(orig, "diag", None)
        message_primary = getattr(diag, "message_primary", None) if diag else None

        if sqlstate == "23505":
            return f"Taki rekord już istnieje w bazie danych ({message_primary or 'duplikat wartości unikalnej'})."
        if sqlstate == "23503":
            return f"Naruszenie powiązania klucza obcego ({message_primary or 'rekord jest powiązany z innymi danymi'})."
        if sqlstate == "23514":
            return f"Wartość nie spełnia wymagań bazy danych ({message_primary or 'błąd więzów CHECK'})."
        if message_primary:
            return message_primary
        return str(orig).strip()
    return str(exc).strip()


def domyslny_pracownik_serwisu(serwis_id: int) -> int | None:
    """Zwraca ID kierownika lub pierwszego pracownika danej filii (fallback dla admina)."""
    kierownik = db.session.execute(
        db.select(Pracownik)
        .filter_by(serwis_id=serwis_id, stanowisko_id=2)
        .order_by(Pracownik.id)
    ).scalars().first()
    if kierownik is not None:
        return kierownik.id

    dowolny = db.session.execute(
        db.select(Pracownik).filter_by(serwis_id=serwis_id).order_by(Pracownik.id)
    ).scalars().first()
    if dowolny is not None:
        return dowolny.id

    globalny = db.session.execute(
        db.select(Pracownik).order_by(Pracownik.id)
    ).scalars().first()
    return globalny.id if globalny is not None else None
