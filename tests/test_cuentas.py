"""Cuentas: una sola principal, archivar frente a eliminar, saldos y transferencias."""
from datetime import date

import pytest

from app.db import db
from app.models import Cuenta, Movimiento
from app.routes.configuracion import Cuentas
from app.services.saldos import calcular_saldos, saldos_de_cuentas
from app.services.validacion import ErrorValidacion

seccion = Cuentas()


def test_saldo_es_inicial_mas_ingresos_menos_gastos_con_transferencias_neutras():
    saldos = calcular_saldos({1: 100, 2: 50}, [
        ("ingreso", 1, None, 1_000), ("gasto", 1, None, 300), ("transferencia", 1, 2, 200),
    ])
    assert saldos == {1: 600, 2: 250}
    assert sum(saldos.values()) == 100 + 50 + 1_000 - 300  # la transferencia no cambia el total


def test_saldos_desde_la_base(base):
    db.session.add_all([
        Movimiento(fecha=date(2026, 10, 1), monto=200_000, tipo="ingreso", descripcion="i", cuenta_id=base["principal"].id),
        Movimiento(fecha=date(2026, 10, 2), monto=50_000, tipo="gasto", descripcion="g", cuenta_id=base["principal"].id),
        Movimiento(fecha=date(2026, 10, 3), monto=100_000, tipo="transferencia", descripcion="t",
                   cuenta_id=base["principal"].id, cuenta_destino_id=base["ahorro"].id),
    ])
    db.session.commit()
    saldos = saldos_de_cuentas()
    assert saldos[base["principal"].id] == 500_000 + 200_000 - 50_000 - 100_000
    assert saldos[base["ahorro"].id] == 1_000_000 + 100_000


def form(**kw):
    datos = {"nombre": "Nueva", "banco": "Banco", "tipo": "ahorro", "saldo_inicial": "0"}
    datos.update(kw)
    return datos


def test_crear_cuenta_principal_pasa_la_anterior_a_ahorro(base):
    aviso = seccion.guardar(None, form(nombre="Otra principal", tipo="principal"))
    db.session.commit()
    assert "pasó a cuenta de ahorro" in aviso
    assert Cuenta.query.filter_by(tipo="principal", activa=True).count() == 1
    assert db.session.get(Cuenta, base["principal"].id).tipo == "ahorro"


def test_no_se_puede_dejar_el_sistema_sin_cuenta_principal(base):
    with pytest.raises(ErrorValidacion, match="cuenta principal"):
        seccion.guardar(base["principal"], form(nombre="Principal", tipo="ahorro"))


def test_no_se_puede_eliminar_la_cuenta_principal(base):
    with pytest.raises(ErrorValidacion, match="principal"):
        seccion.borrar(base["principal"])


def test_cuenta_con_saldo_no_se_elimina(base):
    with pytest.raises(ErrorValidacion, match="saldo"):
        seccion.borrar(base["ahorro"])


def test_cuenta_sin_movimientos_se_elimina_del_todo(base):
    vacia = Cuenta(nombre="Vacía", tipo="ahorro", saldo_inicial=0)
    db.session.add(vacia)
    db.session.commit()
    assert "eliminada" in seccion.borrar(vacia)
    db.session.commit()
    assert Cuenta.query.filter_by(nombre="Vacía").first() is None


def test_cuenta_con_historial_se_archiva_y_se_puede_reactivar(base):
    cuenta = Cuenta(nombre="Tenpo", tipo="ahorro", saldo_inicial=0)
    db.session.add(cuenta)
    db.session.flush()
    db.session.add_all([
        Movimiento(fecha=date(2026, 10, 1), monto=10_000, tipo="transferencia", descripcion="entra",
                   cuenta_id=base["principal"].id, cuenta_destino_id=cuenta.id),
        Movimiento(fecha=date(2026, 10, 2), monto=10_000, tipo="transferencia", descripcion="sale",
                   cuenta_id=cuenta.id, cuenta_destino_id=base["principal"].id),
    ])
    db.session.commit()  # saldo final 0, pero con historial
    assert "archivada" in seccion.borrar(cuenta)
    db.session.commit()
    assert cuenta.activa is False
    assert Movimiento.query.count() == 2  # el historial se conserva
    seccion.reactivar(cuenta)
    assert cuenta.activa is True


def test_validaciones_de_cuenta(base):
    with pytest.raises(ErrorValidacion, match="Nombre"):
        seccion.guardar(None, form(nombre="  "))
    with pytest.raises(ErrorValidacion, match="Saldo inicial"):
        seccion.guardar(None, form(saldo_inicial="abc"))
    with pytest.raises(ErrorValidacion, match="Tipo"):
        seccion.guardar(None, form(tipo="inventado"))


def test_al_editar_una_cuenta_el_monto_escrito_es_el_saldo_actual(base):
    """Con movimientos de por medio, lo que el usuario escribe debe ser lo que ve como saldo actual."""
    efectivo = Cuenta(nombre="Efectivo", tipo="efectivo", saldo_inicial=20_000)
    db.session.add(efectivo)
    db.session.flush()
    db.session.add_all([
        Movimiento(fecha=date(2026, 10, 2), monto=30_000, tipo="transferencia", descripcion="t",
                   cuenta_id=base["principal"].id, cuenta_destino_id=efectivo.id),
        Movimiento(fecha=date(2026, 10, 7), monto=8_000, tipo="gasto", descripcion="Feria", cuenta_id=efectivo.id),
    ])
    db.session.commit()
    assert saldos_de_cuentas()[efectivo.id] == 42_000        # 20.000 + 30.000 - 8.000
    assert seccion.valores(efectivo)["saldo_inicial"] == 42_000   # el formulario muestra el saldo actual

    seccion.guardar(efectivo, form(nombre="Efectivo", tipo="efectivo", saldo_inicial="50.000"))
    db.session.commit()
    assert saldos_de_cuentas()[efectivo.id] == 50_000        # justo lo que se escribió
    assert efectivo.saldo_inicial == 28_000                  # 50.000 - 22.000 de movimientos


def test_al_crear_una_cuenta_el_monto_es_el_saldo_inicial(base):
    seccion.guardar(None, form(nombre="Tenpo", saldo_inicial="75.000"))
    db.session.commit()
    nueva = Cuenta.query.filter_by(nombre="Tenpo").one()
    assert nueva.saldo_inicial == 75_000 and saldos_de_cuentas()[nueva.id] == 75_000


def test_se_puede_dejar_el_saldo_actual_en_cero_aunque_haya_movimientos(base):
    seccion.guardar(base["ahorro"], form(nombre="Ahorro", tipo="ahorro", saldo_inicial="0"))
    db.session.commit()
    assert saldos_de_cuentas()[base["ahorro"].id] == 0
