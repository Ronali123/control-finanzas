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


# --- cuentas de ahorro (otros bancos): solo indicadores, no tocan el disponible --------------------------------

ACCIONES = {
    "enviar": "Enviar desde mi cuenta principal",
    "recibir": "Ingreso directo a esta cuenta (me lo depositan sin pasar por la principal)",
    "sacar": "Sacar de aquí (retiro)",
    "devolver": "Mover a mi cuenta principal",
}


def mover(cuenta: Cuenta, accion: str, monto: int, fecha: date, mes: str, descripcion: str | None,
          principal: Cuenta | None) -> Movimiento:
    """Movimiento de una cuenta de ahorro. Enviar y mover usan la cuenta principal (transferencia); recibir y sacar son
    depósito/retiro. Ninguno es ingreso ni gasto: solo cambian saldos."""
    if accion not in ACCIONES:
        raise ErrorNegocio("Elige qué quieres hacer.")
    if monto <= 0:
        raise ErrorNegocio("El monto debe ser mayor a 0.")
    if accion in ("enviar", "devolver") and (principal is None or principal.id == cuenta.id):
        raise ErrorNegocio("Necesitas una cuenta principal, distinta de esta, para mover dinero.")
    if accion == "enviar":
        datos = dict(tipo="transferencia", cuenta_id=principal.id, cuenta_destino_id=cuenta.id,
                     descripcion=descripcion or f"Envío a {cuenta.nombre}")
    elif accion == "devolver":
        datos = dict(tipo="transferencia", cuenta_id=cuenta.id, cuenta_destino_id=principal.id,
                     descripcion=descripcion or f"Traspaso de {cuenta.nombre} a {principal.nombre}")
    elif accion == "recibir":
        datos = dict(tipo="deposito", cuenta_id=cuenta.id, descripcion=descripcion or f"Depósito en {cuenta.nombre}")
    else:
        datos = dict(tipo="retiro", cuenta_id=cuenta.id, descripcion=descripcion or f"Retiro de {cuenta.nombre}")
    mov = Movimiento(fecha=fecha, monto=monto, mes=mes, **datos)
    db.session.add(mov)
    db.session.commit()
    return mov


def efecto_en_cuenta(mov: Movimiento, cuenta_id: int) -> int:
    """Cuánto sube (+) o baja (−) el saldo de `cuenta_id` por este movimiento."""
    if mov.tipo == "transferencia":
        return (mov.monto if mov.cuenta_destino_id == cuenta_id else 0) - (mov.monto if mov.cuenta_id == cuenta_id else 0)
    if mov.cuenta_id != cuenta_id:
        return 0
    return mov.monto if mov.tipo in ("ingreso", "deposito", "avance") else -mov.monto


def historial(cuenta: Cuenta, limite: int = 60) -> list[Movimiento]:
    return (Movimiento.query.filter(db.or_(Movimiento.cuenta_id == cuenta.id, Movimiento.cuenta_destino_id == cuenta.id))
            .order_by(Movimiento.fecha.desc(), Movimiento.id.desc()).limit(limite).all())


def de_movimiento(movimiento_id: int) -> AhorroGuardado | None:
    return AhorroGuardado.query.filter_by(movimiento_id=movimiento_id).first()
