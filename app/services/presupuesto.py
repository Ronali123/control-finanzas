"""Presupuesto mensual por categoría: montos, avance (barras) y semáforo del mes. Usa la base de datos, no Flask.

«Gastado» en una categoría es lo mismo que muestra la torta del dashboard: gastos del mes en esa categoría, incluidas las
compras con tarjeta (por su categoría) y las cuotas ya facturadas. Así el presupuesto mide EN QUÉ gastas, no cuándo sale la plata.
"""
from dataclasses import dataclass
from datetime import date

from ..db import db
from ..models import Categoria, PresupuestoMensual
from . import consultas, fechas, tarjetas
from .presupuesto_calculo import color_barra, porcentaje, porcentaje_de_dias, semaforo_mes


@dataclass(frozen=True)
class FilaPresupuesto:
    categoria: Categoria
    presupuesto: int      # 0 = sin presupuesto definido
    gastado: int
    sugerido: int | None

    @property
    def pct(self) -> int:
        return porcentaje(self.gastado, self.presupuesto)

    @property
    def color(self) -> str:
        return color_barra(self.pct)

    @property
    def restante(self) -> int:
        return self.presupuesto - self.gastado


@dataclass(frozen=True)
class Semaforo:
    color: str            # verde | amarillo | rojo
    pct_gastado: int      # % del presupuesto total ya gastado
    pct_dias: int         # % de días del mes transcurridos
    presupuesto: int
    gastado: int


def presupuestos_del_mes(mes: str) -> dict[int, int]:
    return {p.categoria_id: p.monto for p in PresupuestoMensual.query.filter_by(mes=mes).all()}


def gastado_por_categoria(mes: str, hoy: date) -> dict[int | None, int]:
    """Gasto del mes por categoria_id (hasta hoy si es el mes en curso)."""
    inicio, fin = fechas.rango_mes(mes)
    tope = min(fin, hoy)
    if tope < inicio:
        return {}
    extra = tarjetas.tarjetas_del_mes(mes, hoy).por_categoria
    return {d["id"]: d["total"] for d in consultas.gastos_por_categoria(inicio, tope, extra)}


def filas_del_mes(mes: str, hoy: date) -> list[FilaPresupuesto]:
    """Una fila por categoría de gasto activa, o con gasto/presupuesto en el mes. Primero las que tienen presupuesto."""
    presupuestos = presupuestos_del_mes(mes)
    gastado = gastado_por_categoria(mes, hoy)
    categorias = Categoria.query.filter_by(tipo="gasto").order_by(Categoria.nombre).all()
    filas = [
        FilaPresupuesto(c, presupuestos.get(c.id, 0), gastado.get(c.id, 0), c.presupuesto_sugerido)
        for c in categorias if c.activa or c.id in presupuestos or gastado.get(c.id)
    ]
    return sorted(filas, key=lambda f: (f.presupuesto == 0, f.categoria.nombre))


def fijar(mes: str, categoria_id: int, monto: int) -> None:
    """Define el presupuesto de una categoría; 0 lo quita."""
    fila = PresupuestoMensual.query.filter_by(mes=mes, categoria_id=categoria_id).first()
    if monto <= 0:
        if fila is not None:
            db.session.delete(fila)
    elif fila is None:
        db.session.add(PresupuestoMensual(mes=mes, categoria_id=categoria_id, monto=monto))
    else:
        fila.monto = monto


def copiar_mes_anterior(mes: str) -> int:
    """Copia el presupuesto del mes anterior a las categorías que aún no tienen monto este mes. Devuelve cuántas copió."""
    actuales = presupuestos_del_mes(mes)
    copiadas = 0
    for p in PresupuestoMensual.query.filter_by(mes=fechas.mes_anterior(mes)).all():
        if p.categoria_id not in actuales:
            db.session.add(PresupuestoMensual(mes=mes, categoria_id=p.categoria_id, monto=p.monto))
            copiadas += 1
    db.session.commit()
    return copiadas


def semaforo_del_mes(hoy: date) -> Semaforo | None:
    """Presupuesto gastado vs. días transcurridos del mes en curso. None si no hay presupuesto definido.

    Se compara solo lo gastado en las categorías que tienen presupuesto (sin él no hay contra qué medirlo)."""
    mes = fechas.mes_clave(hoy)
    presupuestos = presupuestos_del_mes(mes)
    total = sum(presupuestos.values())
    if total <= 0:
        return None
    gastado_cat = gastado_por_categoria(mes, hoy)
    gastado = sum(gastado_cat.get(cid, 0) for cid in presupuestos)
    pct_gastado = porcentaje(gastado, total)
    pct_dias = porcentaje_de_dias(hoy.day, fechas.ultimo_dia_mes(hoy.year, hoy.month))
    return Semaforo(semaforo_mes(pct_gastado, pct_dias), pct_gastado, pct_dias, total, gastado)
