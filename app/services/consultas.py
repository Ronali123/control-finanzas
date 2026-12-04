"""Consultas que arman los datos del dashboard. Los cálculos puros viven en disponible.py."""
from datetime import date, timedelta

from sqlalchemy import func

from ..db import db
from ..models import (
    AhorroGuardado, Categoria, Credito, Cuenta, GastoProgramado, IngresoProgramado, InstanciaGastoProgramado, Movimiento,
)
from . import ahorro, ajustes, fechas, tarjetas
from .disponible import EntradaDisponible, calcular_disponible
from .programados import credito_vigente, monto_estimado
from .saldos import saldos_de_cuentas


def _suma(consulta) -> int:
    return consulta.scalar() or 0


def mes_activo(hoy: date) -> str:
    """Mes con el que trabajas ahora: el de hoy, o uno posterior si ya recibiste un ingreso que lo paga
    (p. ej. el sueldo del 25/10 asignado a noviembre)."""
    ultimo = db.session.query(func.max(Movimiento.mes)).filter(
        Movimiento.tipo == "ingreso", Movimiento.fecha <= hoy).scalar()
    return max(fechas.mes_clave(hoy), ultimo or "")


def enviado_a_otras_cuentas(mes: str, hoy: date) -> int:
    """Neto de las transferencias del mes entre la cuenta principal y otras cuentas (ahorro, efectivo...): lo que sale menos lo que vuelve.
    No incluye la transferencia del ahorro del mes, que el disponible ya descuenta como «ahorro planificado»."""
    principales = [c.id for c in Cuenta.query.filter_by(tipo="principal", activa=True).all()]
    if not principales:
        return 0
    guardados = [g.movimiento_id for g in AhorroGuardado.query.filter(AhorroGuardado.movimiento_id.isnot(None)).all()]
    base = db.session.query(func.sum(Movimiento.monto)).filter(
        Movimiento.tipo == "transferencia", Movimiento.mes == mes, Movimiento.fecha <= hoy, Movimiento.id.notin_(guardados))
    salen = _suma(base.filter(Movimiento.cuenta_id.in_(principales), Movimiento.cuenta_destino_id.notin_(principales)))
    vuelven = _suma(base.filter(Movimiento.cuenta_destino_id.in_(principales), Movimiento.cuenta_id.notin_(principales)))
    return salen - vuelven


def ingresos_extra(mes: str, hoy: date) -> list[Movimiento]:
    """Ingresos ya recibidos del mes que no vienen de un ingreso programado (sueldo): transferencias, otros ingresos, etc."""
    return (Movimiento.query.filter(Movimiento.tipo == "ingreso", Movimiento.mes == mes, Movimiento.fecha <= hoy,
                                    Movimiento.ingreso_programado_id.is_(None))
            .order_by(Movimiento.fecha.desc(), Movimiento.id.desc()).all())


def resumen_mes(hoy: date, mes: str | None = None) -> dict:
    """Entradas y resultado del disponible real y por día del mes `mes` (por defecto el de `hoy`).
    Un movimiento cuenta en el mes al que pertenece (`Movimiento.mes`), no necesariamente el de su fecha."""
    mes = mes or fechas.mes_clave(hoy)
    ingresos = db.session.query(func.sum(Movimiento.monto)).filter(
        Movimiento.tipo == "ingreso", Movimiento.mes == mes)
    recibidos = _suma(ingresos.filter(Movimiento.fecha <= hoy))
    registrados_a_futuro = _suma(ingresos.filter(Movimiento.fecha > hoy))

    activos = IngresoProgramado.query.filter_by(activo=True).all()
    pendientes_de_recibir = []
    for ip in activos:
        ya_recibido = Movimiento.query.filter(
            Movimiento.ingreso_programado_id == ip.id, Movimiento.mes == mes).first()
        if ya_recibido is None:
            pendientes_de_recibir.append(ip)
    esperados = registrados_a_futuro + sum(ip.monto for ip in pendientes_de_recibir)

    # «Gastado» = dinero que ya salió de tus cuentas. Lo comprado con tarjeta (movimientos con tarjeta_id) no cuenta aquí:
    # queda «por pagar con tarjeta» dentro de lo comprometido y pasa a gastado recién cuando pagas la tarjeta.
    tarjetas_mes = tarjetas.tarjetas_del_mes(mes, hoy)
    gastado = tarjetas_mes.pagado + _suma(db.session.query(func.sum(Movimiento.monto)).filter(
        Movimiento.tipo == "gasto", Movimiento.tarjeta_id.is_(None), Movimiento.mes == mes, Movimiento.fecha <= hoy))
    comprometido = tarjetas_mes.por_pagar + _suma(db.session.query(func.sum(InstanciaGastoProgramado.monto_estimado)).filter(
        InstanciaGastoProgramado.mes == mes, InstanciaGastoProgramado.estado == "pendiente"))

    entrada = EntradaDisponible(
        ingresos_recibidos=recibidos, ingresos_esperados=esperados, gastado_hasta_hoy=gastado,
        comprometido_pendiente=comprometido, ahorro_planificado=ahorro.planificado_del_mes(mes),
        hoy=hoy, proximo_ingreso=fechas.proximo_ingreso(hoy, [ip.fecha_en for ip in activos]),
        enviado_a_otras_cuentas=enviado_a_otras_cuentas(mes, hoy),
    )
    resultado = calcular_disponible(entrada)
    return {
        "mes": mes, "entrada": entrada, "resultado": resultado, "tarjetas": tarjetas_mes,
        "ingresos_por_recibir": pendientes_de_recibir,
        "fecha_ingreso_esperado": {
            ip.id: ip.fecha_en(*fechas.partir_mes(mes)) for ip in pendientes_de_recibir},
    }


def partidas_de_cifras(hoy: date, mes: str) -> dict:
    """Las partidas que forman «Gastado hasta hoy» y «Comprometido pendiente» del Dashboard (misma lógica que `resumen_mes`).

    Cada partida: fecha, descripcion, mes (el que afecta), monto, tarjeta (o None) y `anterior` (su mes es anterior al
    del Dashboard). La suma de cada lista es exactamente la cifra mostrada."""
    de_tarjetas = tarjetas.partidas_del_mes(mes, hoy)
    gastado = [{"fecha": m.fecha, "descripcion": m.descripcion, "mes": m.mes_asignado, "monto": m.monto, "tarjeta": None}
               for m in Movimiento.query.filter(Movimiento.tipo == "gasto", Movimiento.tarjeta_id.is_(None),
                                                Movimiento.mes == mes, Movimiento.fecha <= hoy).all()]
    gastado += de_tarjetas["gastado"]
    comprometido = [{"fecha": i.fecha_vencimiento, "descripcion": i.gasto_programado.nombre + " (programado)", "mes": i.mes,
                     "monto": i.monto_estimado, "tarjeta": None}
                    for i in InstanciaGastoProgramado.query.filter_by(mes=mes, estado="pendiente").all()]
    comprometido += de_tarjetas["por_pagar"]
    for lista in (gastado, comprometido):
        lista.sort(key=lambda p: (p["fecha"], p["descripcion"]))
        for p in lista:
            p["anterior"] = p["mes"] < mes
    return {"gastado": gastado, "comprometido": comprometido}


def gastos_del_mes(mes: str, hasta: date | None = None) -> list[dict]:
    """Gasto por categoría de lo que pertenece a `mes` (y, si se indica, ocurrido hasta esa fecha)."""
    filtros = [Movimiento.mes == mes]
    if hasta is not None:
        filtros.append(Movimiento.fecha <= hasta)
    return _por_categoria(filtros)


def gastos_por_categoria(inicio: date, fin: date, extra: dict | None = None) -> list[dict]:
    """Gasto por categoría de un rango de fechas. `extra` suma montos por categoria_id (cuotas ya facturadas)."""
    return _por_categoria([Movimiento.fecha >= inicio, Movimiento.fecha <= fin], extra)


def _por_categoria(filtros: list, extra: dict | None = None) -> list[dict]:
    filas = (
        db.session.query(Categoria.id, Categoria.nombre, Categoria.color, Categoria.icono, func.sum(Movimiento.monto))
        .join(Categoria, Categoria.id == Movimiento.categoria_id, isouter=True)
        .filter(Movimiento.tipo == "gasto", *filtros)
        .group_by(Categoria.id, Categoria.nombre, Categoria.color, Categoria.icono)  # Postgres exige agrupar todo lo seleccionado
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


def proximos_vencimientos(hoy: date, dias: int = 10, resumenes_tarjetas=(), mes_activo: str | None = None) -> list[dict]:
    """Instancias pendientes del mes que vencen dentro de `dias` (incluye vencidas) y, cerca de fin de
    mes, las del mes siguiente que aún no se generaron."""
    limite = hoy + timedelta(days=dias)
    mes = mes_activo or fechas.mes_clave(hoy)
    items = []
    pendientes = (InstanciaGastoProgramado.query.filter(InstanciaGastoProgramado.estado == "pendiente")
                  .filter(InstanciaGastoProgramado.mes.in_({mes, fechas.mes_clave(hoy)})).all())
    for inst in pendientes:
        venc = inst.fecha_vencimiento
        if venc <= limite:
            items.append({"nombre": inst.gasto_programado.nombre, "fecha": venc, "monto": inst.monto_estimado,
                          "vencido": venc < hoy, "instancia_id": inst.id})
    clave_sig = fechas.mes_despues(mes)
    año_sig, mes_sig = fechas.partir_mes(clave_sig)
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
        if r.por_pagar > 0 and r.cierre is not None:
            limite_pago = r.cierre - timedelta(days=1)
            if limite_pago <= limite:
                items.append({"nombre": f"Pagar tarjeta {r.tarjeta.nombre} antes del cierre", "fecha": limite_pago,
                              "monto": r.por_pagar, "vencido": limite_pago < hoy,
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
