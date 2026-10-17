"""Gastos programados: generación mensual de instancias pendientes, pago, deshacer y créditos.

Usa la base de datos pero no depende de Flask.
"""
from datetime import date

from ..db import db
from ..models import (
    Categoria, Credito, GastoProgramado, InstanciaGastoProgramado, IngresoProgramado, Movimiento,
)
from . import ajustes, fechas, uf


class ErrorNegocio(Exception):
    """Operación no permitida por una regla de negocio (se muestra al usuario)."""


# --- estimaciones -----------------------------------------------------------------------------

def monto_estimado(gp: GastoProgramado, valor_uf_actual: int) -> int:
    """Fijo: su monto. Cuota de crédito en UF: cuota x valor UF vigente (redondeo half-up)."""
    credito = gp.credito
    if credito is not None and credito.moneda == "UF":
        return uf.uf_a_clp(credito.cuota, valor_uf_actual)
    return gp.monto


def credito_vigente(credito: Credito | None) -> bool:
    """Un crédito deja de generar cuotas al archivarse o al pagar todas."""
    return credito is None or (credito.activo and credito.cuotas_pagadas < credito.cuotas_total)


# --- generación -------------------------------------------------------------------------------

def generar_instancias(mes: str) -> int:
    """Crea (si faltan) las instancias pendientes de `mes` y refresca el estimado de las pendientes
    (p. ej. cuando cambia el valor de la UF). Devuelve cuántas instancias nuevas creó."""
    valor_uf = ajustes.valor_uf()
    creadas = 0
    for gp in GastoProgramado.query.filter_by(activo=True).all():
        if not credito_vigente(gp.credito):
            continue
        estimado = monto_estimado(gp, valor_uf)
        inst = InstanciaGastoProgramado.query.filter_by(gasto_programado_id=gp.id, mes=mes).first()
        if inst is None:
            db.session.add(InstanciaGastoProgramado(gasto_programado_id=gp.id, mes=mes, monto_estimado=estimado))
            creadas += 1
        elif inst.estado == "pendiente" and inst.monto_estimado != estimado:
            inst.monto_estimado = estimado
    db.session.commit()
    return creadas


# --- pago -------------------------------------------------------------------------------------

def pagar_instancia(inst: InstanciaGastoProgramado, monto_real: int, fecha: date, cuenta_id: int) -> Movimiento:
    """Registra el gasto real, marca la instancia como pagada y, si es cuota de crédito, la cuenta."""
    if inst.estado == "pagado":
        raise ErrorNegocio("Este gasto ya está pagado.")
    gp = inst.gasto_programado
    mov = Movimiento(
        fecha=fecha, monto=monto_real, descripcion=gp.nombre, tipo="gasto",
        categoria_id=gp.categoria_id, cuenta_id=cuenta_id,
    )
    db.session.add(mov)
    db.session.flush()
    inst.monto_real = monto_real
    inst.estado = "pagado"
    inst.movimiento_id = mov.id
    credito = gp.credito
    if credito is not None:
        credito.cuotas_pagadas += 1
        if credito.cuotas_pagadas >= credito.cuotas_total:
            gp.activo = False  # último pago: ya no se generan más cuotas
    db.session.commit()
    return mov


def deshacer_pago(inst: InstanciaGastoProgramado) -> None:
    """Revierte un pago: borra el movimiento y deja la instancia pendiente otra vez."""
    if inst.estado != "pagado":
        return
    gp = inst.gasto_programado
    mov = inst.movimiento
    inst.estado = "pendiente"
    inst.monto_real = None
    inst.movimiento_id = None
    db.session.flush()
    if mov is not None:
        db.session.delete(mov)
    credito = gp.credito
    if credito is not None:
        credito.cuotas_pagadas = max(0, credito.cuotas_pagadas - 1)
        if credito.activo and credito.cuotas_pagadas < credito.cuotas_total:
            gp.activo = True
    db.session.commit()


def instancia_de_movimiento(movimiento_id: int) -> InstanciaGastoProgramado | None:
    return InstanciaGastoProgramado.query.filter_by(movimiento_id=movimiento_id).first()


def registrar_ingreso_recibido(ip: IngresoProgramado, monto: int, fecha: date, cuenta_id: int) -> Movimiento:
    mov = Movimiento(
        fecha=fecha, monto=monto, descripcion=ip.nombre, tipo="ingreso",
        categoria_id=ip.categoria_id, cuenta_id=cuenta_id, ingreso_programado_id=ip.id,
    )
    db.session.add(mov)
    db.session.commit()
    return mov


# --- créditos ---------------------------------------------------------------------------------

CATEGORIA_CREDITO = {
    "hipotecario": ("Crédito hipotecario", "#7c3aed", "🏠"),
    "consumo": ("Crédito de consumo", "#db2777", "💳"),
}


def categoria_de_credito(tipo: str) -> Categoria:
    nombre, color, icono = CATEGORIA_CREDITO[tipo]
    cat = Categoria.query.filter_by(nombre=nombre, tipo="gasto").first()
    if cat is None:
        cat = Categoria(nombre=nombre, tipo="gasto", color=color, icono=icono)
        db.session.add(cat)
        db.session.flush()
    return cat


def sincronizar_gasto_de_credito(credito: Credito) -> GastoProgramado:
    """Mantiene el GastoProgramado (la cuota mensual) alineado con los datos del crédito."""
    gp = credito.gasto_programado
    if gp is None:
        gp = GastoProgramado(tipo="fijo", monto=0)
        db.session.add(gp)
        credito.gasto_programado = gp
    gp.nombre = credito.nombre
    gp.categoria_id = categoria_de_credito(credito.tipo).id
    gp.dia_vencimiento = credito.dia_vencimiento
    gp.cuenta_id = credito.cuenta_id
    gp.monto = credito.cuota if credito.moneda == "CLP" else uf.uf_a_clp(credito.cuota, ajustes.valor_uf())
    gp.activo = credito_vigente(credito)
    return gp
