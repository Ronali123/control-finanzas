"""Datos de lectura para el Dashboard: gasto acumulado del mes, top de gastos y alertas.

Solo lee lo que ya existe (no cambia reglas de negocio). Las funciones puras (`acumular`, `ritmo_ideal`, `alertas`)
no tocan la base; las que consultan están al final del módulo.
"""
from datetime import date

from sqlalchemy import func

from ..db import db
from ..models import InstanciaGastoProgramado, Movimiento
from . import fechas

UMBRAL_CATEGORIA = 90        # % del presupuesto de una categoría desde el que se avisa
UMBRAL_BOLETA_VARIABLE = 25  # % sobre el estimado (promedio) desde el que se avisa en una boleta variable


def acumular(gasto_por_dia: dict[int, int], dias_mes: int, hasta_dia: int) -> list[int]:
    """Gasto acumulado día a día (índice 0 = día 1) hasta `hasta_dia` inclusive."""
    total, serie = 0, []
    for dia in range(1, min(hasta_dia, dias_mes) + 1):
        total += gasto_por_dia.get(dia, 0)
        serie.append(total)
    return serie


def ritmo_ideal(presupuesto_total: int, dias_mes: int) -> list[int]:
    """Línea recta de 0 al presupuesto total del mes: lo que habrías gastado cada día si fueras parejo."""
    return [presupuesto_total * dia // dias_mes for dia in range(1, dias_mes + 1)]


def alertas(principales: list[dict], disponible_real: int, semaforo_color: str | None, boletas: list[dict],
            vencidos: int) -> list[dict]:
    """Avisos del mes, de lo más urgente a lo menos. Cada uno: {"nivel": "urgente"|"aviso", "texto": str}."""
    lista = []
    if disponible_real < 0:
        lista.append({"nivel": "urgente", "texto": "El disponible real del mes es negativo: lo comprometido y gastado supera tus ingresos."})
    for p in principales:
        if p["presupuesto"] and p["pct"] > UMBRAL_CATEGORIA:
            lista.append({"nivel": "urgente", "texto": f"{p['nombre']} va en {p['pct']} % de su presupuesto (sobre el {UMBRAL_CATEGORIA} %)."})
    if semaforo_color == "rojo":
        lista.append({"nivel": "urgente", "texto": "El gasto del mes va más rápido que los días transcurridos (semáforo rojo)."})
    elif semaforo_color == "amarillo":
        lista.append({"nivel": "aviso", "texto": "El gasto del mes se acerca al ritmo de los días transcurridos (semáforo amarillo)."})
    for b in boletas:
        if b["estimado"] > 0 and b["real"] * 100 >= b["estimado"] * (100 + UMBRAL_BOLETA_VARIABLE):
            sobre = round((b["real"] - b["estimado"]) * 100 / b["estimado"])
            lista.append({"nivel": "aviso", "texto": f"La boleta de {b['nombre']} salió {sobre} % sobre su promedio."})
    if vencidos:
        lista.append({"nivel": "urgente", "texto": f"Tienes {vencidos} pago{'s' if vencidos != 1 else ''} vencido{'s' if vencidos != 1 else ''}."})
    return lista


# ---------- consultas ----------

def _gasto_por_dia(mes: str, hasta: date | None = None) -> dict[int, int]:
    """Gasto del mes (mismo criterio que el gasto por categoría) sumado por día; lo fuera del mes se ubica en su borde."""
    inicio, fin = fechas.rango_mes(mes)
    filtros = [Movimiento.tipo == "gasto", Movimiento.mes == mes]
    if hasta is not None:
        filtros.append(Movimiento.fecha <= hasta)
    por_dia: dict[int, int] = {}
    for fecha, total in db.session.query(Movimiento.fecha, func.sum(Movimiento.monto)).filter(*filtros).group_by(Movimiento.fecha):
        dia = 1 if fecha < inicio else fin.day if fecha > fin else fecha.day
        por_dia[dia] = por_dia.get(dia, 0) + total
    return por_dia


def gasto_acumulado(mes: str, hoy: date, presupuesto_total: int) -> dict:
    """Series para el gráfico: este mes (hasta hoy), el mes anterior completo y el ritmo ideal. Montos en CLP."""
    inicio, fin = fechas.rango_mes(mes)
    dias = fin.day
    hasta_dia = 0 if hoy < inicio else dias if hoy > fin else hoy.day
    actual = acumular(_gasto_por_dia(mes, hoy), dias, hasta_dia)
    anterior_mes = fechas.mes_anterior(mes)
    dias_ant = fechas.rango_mes(anterior_mes)[1].day
    anterior = acumular(_gasto_por_dia(anterior_mes), dias_ant, dias_ant)
    return {"dias": dias, "hoy": hasta_dia, "actual": actual, "anterior": anterior,
            "ideal": ritmo_ideal(presupuesto_total, dias) if presupuesto_total > 0 else [],
            "anterior_al_dia": anterior[min(hasta_dia, len(anterior)) - 1] if hasta_dia and anterior else 0,
            "ideal_al_dia": (presupuesto_total * hasta_dia // dias) if presupuesto_total > 0 else 0}


def top_gastos(mes: str, hoy: date, cantidad: int = 5) -> list[Movimiento]:
    """Los gastos más grandes del mes (hasta hoy)."""
    return (Movimiento.query.filter(Movimiento.tipo == "gasto", Movimiento.mes == mes, Movimiento.fecha <= hoy)
            .order_by(Movimiento.monto.desc(), Movimiento.fecha.desc()).limit(cantidad).all())


def boletas_pagadas(mes: str) -> list[dict]:
    """Boletas del mes ya pagadas con su monto real y el estimado (promedio) con que se esperaban."""
    filas = InstanciaGastoProgramado.query.filter_by(mes=mes, estado="pagado").all()
    return [{"nombre": i.gasto_programado.nombre, "real": i.monto_real or 0, "estimado": i.monto_estimado}
            for i in filas if i.gasto_programado.tipo == "variable_recurrente"]
