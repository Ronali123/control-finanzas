"""Gastos programados: generación mensual de instancias pendientes, pago, deshacer y créditos.

Usa la base de datos pero no depende de Flask.
"""
from datetime import date

from ..db import db
from ..models import (
    Categoria, CompraTarjeta, Credito, GastoProgramado, InstanciaGastoProgramado, IngresoProgramado, Movimiento,
    TarjetaCredito,
)
from . import ajustes, fechas, presupuesto_calculo, uf


class ErrorNegocio(Exception):
    """Operación no permitida por una regla de negocio (se muestra al usuario)."""


# --- estimaciones -----------------------------------------------------------------------------

def estimar_variable(gp: GastoProgramado, mes: str | None = None) -> int:
    """Variable recurrente: promedio de los últimos N meses PAGADOS anteriores a `mes` (N = parámetro, 3 por defecto).
    Sin historial usa el monto manual (`gp.monto`)."""
    consulta = (
        InstanciaGastoProgramado.query
        .filter(InstanciaGastoProgramado.gasto_programado_id == gp.id, InstanciaGastoProgramado.estado == "pagado",
                InstanciaGastoProgramado.monto_real.isnot(None))
    )
    if mes:
        consulta = consulta.filter(InstanciaGastoProgramado.mes < mes)
    recientes = [i.monto_real for i in consulta.order_by(InstanciaGastoProgramado.mes.desc()).limit(12).all()]
    promedio = presupuesto_calculo.promedio_estimado(recientes, ajustes.ventana_promedio())
    return gp.monto if promedio is None else promedio


def historial_variable(gp: GastoProgramado) -> list[InstanciaGastoProgramado]:
    """Instancias pagadas del servicio, de la más reciente a la más antigua."""
    return (InstanciaGastoProgramado.query
            .filter_by(gasto_programado_id=gp.id, estado="pagado")
            .order_by(InstanciaGastoProgramado.mes.desc()).all())


def monto_estimado(gp: GastoProgramado, valor_uf_actual: int, mes: str | None = None) -> int:
    """Fijo: su monto. Variable recurrente: promedio de meses pagados. Cuota de crédito en UF: cuota x valor UF vigente
    (redondeo half-up)."""
    if gp.tipo == "variable_recurrente":
        return estimar_variable(gp, mes)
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
        estimado = monto_estimado(gp, valor_uf, mes)
        inst = InstanciaGastoProgramado.query.filter_by(gasto_programado_id=gp.id, mes=mes).first()
        if inst is None:
            db.session.add(InstanciaGastoProgramado(gasto_programado_id=gp.id, mes=mes, monto_estimado=estimado))
            creadas += 1
        elif inst.estado == "pendiente" and inst.monto_estimado != estimado:
            inst.monto_estimado = estimado
    db.session.commit()
    return creadas


def mes_generable(mes: str, hoy: date, activo: str) -> bool:
    """Solo se generan instancias para el mes en curso, el mes activo (el que ya tiene sueldo) y el siguiente."""
    return mes == fechas.mes_clave(hoy) or activo <= mes <= fechas.mes_despues(activo)


# --- pago -------------------------------------------------------------------------------------

def pagar_instancia(inst: InstanciaGastoProgramado, monto_real: int, fecha: date, cuenta_id: int | None = None,
                    tarjeta_id: int | None = None) -> Movimiento:
    """Registra el gasto real, marca la instancia como pagada y, si es cuota de crédito, la cuenta.

    Con `cuenta_id` el dinero sale de esa cuenta. Con `tarjeta_id` se carga a la tarjeta: queda como compra al contado
    «por pagar con tarjeta» (se paga antes del cierre) y el gasto cuenta en su categoría de todos modos."""
    if inst.estado == "pagado":
        raise ErrorNegocio("Este gasto ya está pagado.")
    if cuenta_id is not None and tarjeta_id is not None:
        raise ErrorNegocio("Elige con qué se paga: una cuenta o una tarjeta, no ambas.")
    gp = inst.gasto_programado
    if tarjeta_id is not None:
        from . import tarjetas  # import local: tarjetas ya importa este módulo
        tarjeta = db.session.get(TarjetaCredito, tarjeta_id)
        if tarjeta is None or not tarjeta.activa:
            raise ErrorNegocio("Tarjeta: elige una tarjeta activa.")
        compra = tarjetas.registrar_compra(tarjeta, fecha, gp.nombre, gp.categoria, monto_real, mes=inst.mes).compra
        mov = Movimiento.query.filter_by(compra_tarjeta_id=compra.id).first()
    else:
        mov = Movimiento(
            fecha=fecha, monto=monto_real, descripcion=gp.nombre, tipo="gasto",
            categoria_id=gp.categoria_id, cuenta_id=cuenta_id, mes=inst.mes,  # pertenece al mes de la instancia, se pague cuando se pague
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
        if mov.compra_tarjeta_id is not None:   # pagado con tarjeta: se borra también la compra que lo originó
            from . import tarjetas
            tarjetas.eliminar_compra(db.session.get(CompraTarjeta, mov.compra_tarjeta_id))
        else:
            db.session.delete(mov)
    credito = gp.credito
    if credito is not None:
        credito.cuotas_pagadas = max(0, credito.cuotas_pagadas - 1)
        if credito.activo and credito.cuotas_pagadas < credito.cuotas_total:
            gp.activo = True
    db.session.commit()


def instancia_de_movimiento(movimiento_id: int) -> InstanciaGastoProgramado | None:
    return InstanciaGastoProgramado.query.filter_by(movimiento_id=movimiento_id).first()


def registrar_ingreso_recibido(ip: IngresoProgramado, monto: int, fecha: date, cuenta_id: int,
                               mes: str | None = None) -> Movimiento:
    mov = Movimiento(
        fecha=fecha, monto=monto, descripcion=ip.nombre, tipo="ingreso",
        categoria_id=ip.categoria_id, cuenta_id=cuenta_id, ingreso_programado_id=ip.id, mes=mes,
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
