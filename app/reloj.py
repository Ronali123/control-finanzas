"""Fecha de 'hoy'. Se puede fijar en la configuración (HOY) para pruebas y capturas."""
from datetime import date

from flask import current_app


def hoy() -> date:
    return current_app.config.get("HOY") or date.today()
