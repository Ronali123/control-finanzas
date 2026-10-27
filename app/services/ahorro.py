"""Ahorro mensual: mientras no lo guardas resta del disponible como «planificado»; al guardarlo se envía a una cuenta de
ahorro (una transferencia) y desde entonces resta el monto real."""
from datetime import date

from ..db import db
from ..models import AhorroGuardado, Cuenta, Movimiento
from . import ajustes
from .programados import ErrorNegocio


def del_mes(mes: str) -> AhorroGuardado | None:
    return AhorroGuardado.query.filter_by(mes=mes).first()


def planificado_del_mes(mes: str) -> int:
    """Lo que el ahorro resta del disponible de `mes`: el monto real si ya lo guardaste, si no el planificado."""
    guardado = del_mes(mes)
    return guardado.monto if guardado else ajustes.ahorro_mensual()


def guardar(mes: str, monto: int, fecha: date, origen: Cuenta, destino: Cuenta) -> AhorroGuardado:
    """Envía el ahorro del mes desde la cuenta principal a una cuenta de ahorro. No es gasto: solo mueve plata."""
    if del_mes(mes) is not None:
        raise ErrorNegocio("El ahorro de este mes ya está guardado.")
    if monto <= 0:
        raise ErrorNegocio("El monto debe ser mayor a 0.")
    if origen.id == destino.id:
        raise ErrorNegocio("La cuenta de ahorro debe ser distinta de tu cuenta principal.")
    mov = Movimiento(fecha=fecha, monto=monto, descripcion=f"Ahorro {mes}", tipo="transferencia",
                     cuenta_id=origen.id, cuenta_destino_id=destino.id, mes=mes)
    db.session.add(mov)
    db.session.flush()
    guardado = AhorroGuardado(mes=mes, monto=monto, movimiento_id=mov.id)
    db.session.add(guardado)
    db.session.commit()
    return guardado


def omitir(mes: str) -> AhorroGuardado:
    """No ahorrar este mes: el ahorro deja de restar y todo vuelve al disponible."""
    if del_mes(mes) is not None:
        raise ErrorNegocio("El ahorro de este mes ya está resuelto.")
    omitido = AhorroGuardado(mes=mes, monto=0, estado="omitido")
    db.session.add(omitido)
    db.session.commit()
    return omitido


def deshacer(guardado: AhorroGuardado) -> None:
    """Revierte el guardado (borra la transferencia) o la omisión: el ahorro vuelve a estar solo planificado."""
    mov = guardado.movimiento
    db.session.delete(guardado)
    db.session.flush()
    if mov is not None:
        db.session.delete(mov)
    db.session.commit()


def de_movimiento(movimiento_id: int) -> AhorroGuardado | None:
    return AhorroGuardado.query.filter_by(movimiento_id=movimiento_id).first()
