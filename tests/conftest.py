"""Fixtures: cada prueba usa una aplicación nueva con base SQLite en memoria y 'hoy' fijo."""
from datetime import date

import pytest

from app import crear_app
from app.db import db
from app.models import Categoria, Cuenta, IngresoProgramado

HOY = date(2026, 10, 17)


@pytest.fixture
def app():
    aplicacion = crear_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://", "HOY": HOY})
    with aplicacion.app_context():
        yield aplicacion
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def base(app):
    """Cuentas, categorías y un sueldo recurrente de $1.800.000 el día 30."""
    principal = Cuenta(nombre="Principal", banco="Itaú", tipo="principal", saldo_inicial=500_000)
    ahorro = Cuenta(nombre="Ahorro", banco="Itaú", tipo="ahorro", saldo_inicial=1_000_000)
    super_ = Categoria(nombre="Supermercado", tipo="gasto")
    internet = Categoria(nombre="Internet", tipo="gasto")
    sueldo_cat = Categoria(nombre="Sueldo", tipo="ingreso")
    db.session.add_all([principal, ahorro, super_, internet, sueldo_cat])
    db.session.flush()
    sueldo = IngresoProgramado(nombre="Sueldo", monto=1_800_000, dia=30, cuenta_id=principal.id, categoria_id=sueldo_cat.id)
    db.session.add(sueldo)
    db.session.commit()
    return {"principal": principal, "ahorro": ahorro, "supermercado": super_, "internet": internet,
            "sueldo_cat": sueldo_cat, "sueldo": sueldo}
