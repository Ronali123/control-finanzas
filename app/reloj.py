"""Fecha de 'hoy' en Chile. Se puede fijar en la configuración (HOY) para pruebas y capturas.

El servidor en la nube trabaja en UTC: sin esto, pasadas las 20:00 en Chile la aplicación creería que ya es mañana.
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo

from flask import current_app

ZONA = ZoneInfo("America/Santiago")


def ahora() -> datetime:
    """Fecha y hora actuales en Chile (sin zona, para compararlas con las fechas guardadas)."""
    return datetime.now(ZONA).replace(tzinfo=None)


def hoy() -> date:
    return current_app.config.get("HOY") or ahora().date()
