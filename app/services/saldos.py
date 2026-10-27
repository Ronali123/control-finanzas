"""Saldos de cuentas.

`calcular_saldos` es una función pura; `saldos_de_cuentas` la alimenta desde la base.
Las transferencias mueven plata entre cuentas y NO son gasto ni ingreso. Un pago de tarjeta baja la cuenta de origen;
un avance sube la cuenta de destino.
"""
from sqlalchemy import func

from ..db import db
from ..models import Cuenta, Movimiento


def calcular_saldos(saldos_iniciales: dict[int, int], movimientos) -> dict[int, int]:
    """movimientos: iterable de (tipo, cuenta_id, cuenta_destino_id, monto)."""
    saldos = dict(saldos_iniciales)
    for tipo, cuenta_id, destino_id, monto in movimientos:
        if tipo == "ingreso" and cuenta_id in saldos:
            saldos[cuenta_id] += monto
        elif tipo in ("gasto", "pago_tarjeta") and cuenta_id in saldos:
            saldos[cuenta_id] -= monto   # un gasto con tarjeta no trae cuenta: no toca ningún saldo
        elif tipo == "deposito" and cuenta_id in saldos:
            saldos[cuenta_id] += monto   # dinero que llega directo a una cuenta de ahorro: no es ingreso del mes
        elif tipo == "retiro" and cuenta_id in saldos:
            saldos[cuenta_id] -= monto   # dinero que sale de una cuenta de ahorro: no es gasto del mes
        elif tipo == "avance" and cuenta_id in saldos:
            saldos[cuenta_id] += monto   # el avance deposita dinero (no es ingreso) y queda como deuda de la tarjeta
        elif tipo == "transferencia":
            if cuenta_id in saldos:
                saldos[cuenta_id] -= monto
            if destino_id in saldos:
                saldos[destino_id] += monto
    return saldos


def saldos_de_cuentas() -> dict[int, int]:
    iniciales = {c.id: c.saldo_inicial for c in Cuenta.query.all()}
    filas = (
        db.session.query(Movimiento.tipo, Movimiento.cuenta_id, Movimiento.cuenta_destino_id, func.sum(Movimiento.monto))
        .group_by(Movimiento.tipo, Movimiento.cuenta_id, Movimiento.cuenta_destino_id)
        .all()
    )
    return calcular_saldos(iniciales, filas)
