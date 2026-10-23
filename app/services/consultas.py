"""Consultas que arman los datos del dashboard. Los cálculos puros viven en disponible.py."""
from datetime import date, timedelta

from sqlalchemy import func

from ..db import db
from ..models import (
    Categoria, Credito, GastoProgramado, IngresoProgramado, InstanciaGastoProgramado, Movimiento,
)
from . import ajustes, fechas, tarjetas
from .disponible import EntradaDisponible, calcular_disponible
from .programados import credito_vigente, monto_estimado
from .saldos import saldos_de_cuentas


def _suma(consulta) -> int:
    return consulta.scalar() or 0


def resumen_mes(hoy: date) -> dict:
    """Entradas y resultado del disponible real y por día para el mes de `hoy`."""
    mes = fechas.mes_clave(hoy)
    inicio, fin = fechas.rango_mes(mes)
    ingresos = db.session.query(func.sum(Movimiento.monto)).filter(
        Movimiento.tipo == "ingreso", Movimiento.fecha >= inicio, Movimiento.fecha <= fin)
    recibidos = _suma(ingresos.filter(Movimiento.fecha <= hoy))
    registrados_a_futuro = _suma(ingresos.filter(Movimiento.fecha > hoy))

    activos = IngresoProgramado.query.filter_by(activo=True).all()
    pendientes_de_recibir = []
    for ip in activos:
        ya_recibido = Movimiento.query.filter(
            Movimiento.ingreso_programado_id == ip.id, Movimiento.fecha >= inicio, Movimiento.fecha <= fin).first()
        if ya_recibido is None:
            pendientes_de_recibir.append(ip)
    esperados = registrados_a_futuro + sum(ip.monto for ip in pendientes_de_recibir)

    # «Gastado» = dinero que ya salió de tus cuentas. Lo comprado con tarjeta (movimientos con tarjeta_id) no cuenta aquí:
    # queda «por pagar con tarjeta» dentro de lo comprometido y pasa a gastado recién cuando pagas la tarjeta.
    tarjetas_mes = tarjetas.tarjetas_del_mes(mes, hoy)
    gastado = tarjetas_mes.pagado + _suma(db.session.query(func.sum(Movimiento.monto)).filter(
        Movimiento.tipo == "gasto", Movimiento.tarjeta_id.is_(None), Movimiento.fecha >= inicio, Movimiento.fecha <= hoy))
    comprometido = tarjetas_mes.por_pagar + _suma(db.session.query(func.sum(InstanciaGastoProgramado.monto_estimado)).filter(
        InstanciaGastoProgramado.mes == mes, InstanciaGastoProgramado.estado == "pendiente"))

    entrada = EntradaDisponible(
        ingresos_recibidos=recibidos, ingresos_esperados=esperados, gastado_hasta_hoy=gastado,
        comprometido_pendiente=comprometido, ahorro_planificado=ajustes.ahorro_mensual(),
        hoy=hoy, proximo_ingreso=fechas.proximo_ingreso(hoy, [ip.fecha_en for ip in activos]),
    )
    resultado = calcular_disponible(entrada)
    return {
        "mes": mes, "entrada": entrada, "resultado": resultado, "tarjetas": tarjetas_mes,
        "ingresos_por_recibir": pendientes_de_recibir,
        "fecha_ingreso_esperado": {
            ip.id: ip.fecha_en(hoy.year, hoy.month) for ip in pendientes_de_recibir},
    }


def gastos_por_categoria(inicio: date, fin: date, extra: dict | None = None) -> list[dict]:
    """Gasto por categoría del rango. `extra` suma montos por categoria_id (cuotas de tarjeta ya facturadas)."""
    filas = (
        db.session.query(Categoria.id, Categoria.nombre, Categoria.color, Categoria.icono, func.sum(Movimiento.monto))
        .join(Categoria, Categoria.id == Movimiento.categoria_id, isouter=True)
        .filter(Movimiento.tipo == "gasto", Movimiento.fecha >= inicio, Movimiento.fecha <= fin)
        .group_by(Movimiento.categoria_id)
        .all()
    )
    datos = [
        {"id": categoria_id, "nombre": nombre or "Sin categoría", "color": color or "#94a3b8", "icono": icono or "🏷️",
         "total": total}
        for categoria_id, nombre, color, icono, total in filas
    ]
    for categoria_id, monto in (extra or {}).items():
        existente = next((d for d in datos if d["id"] == categoria_id), None)
        if existente:
            existente["total"] += monto
        else:
            cat = db.session.get(Categoria, categoria_id)
            datos.append({"id": categoria_id, "nombre": cat.nombre, "color": cat.color, "icono": cat.icono, "total": monto})
    return sorted(datos, key=lambda d: d["total"], reverse=True)


def proximos_vencimientos(hoy: date, dias: int = 10, resumenes_tarjetas=()) -> list[dict]:
    """Instancias pendientes del mes que vencen dentro de `dias` (incluye vencidas) y, cerca de fin de
    mes, las del mes siguiente que aún no se generaron."""
    limite = hoy + timedelta(days=dias)
    mes = fechas.mes_clave(hoy)
    items = []
    pendientes = InstanciaGastoProgramado.query.filter_by(mes=mes, estado="pendiente").all()
    for inst in pendientes:
        venc = inst.fecha_vencimiento
        if venc <= limite:
            items.append({"nombre": inst.gasto_programado.nombre, "fecha": venc, "monto": inst.monto_estimado,
                          "vencido": venc < hoy, "instancia_id": inst.id})
    año_sig, mes_sig = fechas.mes_siguiente(hoy.year, hoy.month)
    clave_sig = f"{año_sig:04d}-{mes_sig:02d}"
    valor_uf = ajustes.valor_uf()
    pendientes_ids = {i.gasto_programado_id for i in pendientes}
    for gp in GastoProgramado.query.filter_by(activo=True).all():
        cred = gp.credito
        if cred is not None:
            restantes = cred.cuotas_restantes - (1 if gp.id in pendientes_ids else 0)
            if not cred.activo or restantes <= 0:
                continue
        if InstanciaGastoProgramado.query.filter_by(gasto_programado_id=gp.id, mes=clave_sig).first():
            continue
        venc = fechas.fecha_en_mes(año_sig, mes_sig, gp.dia_vencimiento)
        if venc <= limite:
            items.append({"nombre": gp.nombre, "fecha": venc, "monto": monto_estimado(gp, valor_uf, clave_sig),
                          "vencido": False, "instancia_id": None})
    for r in resumenes_tarjetas:  # tarjetas: pagar antes del cierre (el día anterior) para que lo comprado no se facture
        if r.total_para_pagar > 0 and r.cierre is not None:
            limite_pago = r.cierre - timedelta(days=1)
            if limite_pago <= limite:
                items.append({"nombre": f"Pagar tarjeta {r.tarjeta.nombre} antes del cierre", "fecha": limite_pago,
                              "monto": r.total_para_pagar, "vencido": limite_pago < hoy or r.por_pagar_cerrados > 0,
                              "instancia_id": None})
    return sorted(items, key=lambda i: i["fecha"])


def ultimos_movimientos(cantidad: int = 8) -> list[Movimiento]:
    return Movimiento.query.order_by(Movimiento.fecha.desc(), Movimiento.id.desc()).limit(cantidad).all()


def deuda_en_creditos() -> int:
    return _suma(db.session.query(func.sum(Credito.saldo)).filter(Credito.activo.is_(True)))


def resumen_cuentas(cuentas) -> dict:
    saldos = saldos_de_cuentas()
    ahorro_total = sum(saldos[c.id] for c in cuentas if c.tipo == "ahorro")
    return {"saldos": saldos, "ahorro_total": ahorro_total, "total": sum(saldos[c.id] for c in cuentas)}
