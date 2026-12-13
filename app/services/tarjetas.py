"""Tarjetas de crédito: lo comprado al CONTADO se controla (por pagar antes del cierre); las cuotas son solo informativas.

Usa la base de datos pero no depende de Flask. Los cálculos puros están en tarjetas_calculo.py.

Cómo se cuenta cada cosa (sin doble conteo):
- Una compra AL CONTADO con tarjeta NO es dinero que salió: queda «por pagar con tarjeta» (comprometido) y baja el disponible
  de inmediato. Al pagar la tarjeta, ese monto pasa de «por pagar» a «gastado» y el disponible no cambia. Cada pago cubre solo lo
  que ya habías registrado cuando pagaste, lo más antiguo primero; lo que sobra (p. ej. las cuotas que vienen en el estado de
  cuenta) es plata nueva que sale y sí baja el disponible de ese mes.
- Una compra EN CUOTAS es solo informativa: queda registrada con los meses en que se factura cada cuota, pero no cuenta como
  «por pagar», no mueve el cupo ni baja el disponible; recién pesa cuando la pagas con el pago de la tarjeta.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func

from ..db import db
from ..models import Categoria, CompraTarjeta, Cuenta, Movimiento, TarjetaCredito
from . import tarjetas_calculo as calc
from .formato import clp
from .programados import ErrorNegocio

MAX_CUOTAS = 60
DIAS_AVISO_CIERRE = 3   # desde cuántos días antes del cierre se destaca el aviso de pago


# --- periodos ---------------------------------------------------------------------------------

def periodos_para(tarjeta: TarjetaCredito, fecha_min: date, fecha_max: date) -> list[calc.Periodo]:
    """Periodos mensuales según el día de cierre de la tarjeta (vacío si no lo tiene)."""
    return calc.periodos_por_cierre(tarjeta.dia_cierre, fecha_min, fecha_max)


def _fecha_fin_cargos(compra: CompraTarjeta) -> date:
    return calc.sumar_meses(compra.fecha, max(1, compra.num_cuotas) + 1)


def cargos_de(compra: CompraTarjeta, periodos: list[calc.Periodo] | None = None) -> list[calc.Cargo]:
    """Cargos (contado o cuotas) de una compra repartidos en periodos de facturación."""
    if periodos is None:
        periodos = periodos_para(compra.tarjeta, compra.fecha, _fecha_fin_cargos(compra))
    return calc.asignar_cargos(compra.fecha, compra.monto_total, compra.num_cuotas, compra.valor_cuota, periodos)


def cargos_de_tarjeta(tarjeta: TarjetaCredito, fecha_min: date, fecha_max: date):
    """(periodos, [(compra, [cargos])]) de todas las compras de la tarjeta, con UNA misma lista de periodos para todas."""
    compras = CompraTarjeta.query.filter_by(tarjeta_id=tarjeta.id).all()
    if compras:
        fecha_min = min([fecha_min] + [c.fecha for c in compras])
        fecha_max = max([fecha_max] + [_fecha_fin_cargos(c) for c in compras])
    periodos = periodos_para(tarjeta, fecha_min, fecha_max)
    return periodos, [(c, cargos_de(c, periodos)) for c in compras]


# --- registrar compras y avances --------------------------------------------------------------

@dataclass
class ResultadoCompra:
    compra: CompraTarjeta
    primer_cargo: calc.Cargo | None
    excede_cupo: bool = False


def _validar_cuotas(monto_total: int, num_cuotas: int, valor_cuota: int) -> int:
    if monto_total <= 0:
        raise ErrorNegocio("El monto debe ser mayor a 0.")
    if not 1 <= num_cuotas <= MAX_CUOTAS:
        raise ErrorNegocio(f"El número de cuotas debe estar entre 1 y {MAX_CUOTAS}.")
    if num_cuotas == 1:
        return monto_total
    return valor_cuota if valor_cuota > 0 else monto_total // num_cuotas


def registrar_compra(tarjeta: TarjetaCredito, fecha: date, descripcion: str, categoria: Categoria, monto_total: int,
                     num_cuotas: int = 1, valor_cuota: int = 0, mes: str | None = None,
                     confirmar: bool = True) -> ResultadoCompra:
    """Registra una compra con tarjeta: contado (num_cuotas=1) o en cuotas. Crea el gasto de hoy (contado o primera cuota).

    `confirmar=False` deja los cambios pendientes en la sesión (sin commit) para que quien llama los una a otros en una
    sola transacción (p. ej. cambiar un gasto ya registrado a tarjeta)."""
    valor_cuota = _validar_cuotas(monto_total, num_cuotas, valor_cuota)
    cupo_previo = resumen_cupo(tarjeta)
    compra = CompraTarjeta(tarjeta_id=tarjeta.id, fecha=fecha, descripcion=descripcion, categoria_id=categoria.id,
                           tipo="compra", monto_total=monto_total, num_cuotas=num_cuotas, valor_cuota=valor_cuota,
                           con_interes=False)
    db.session.add(compra)
    db.session.flush()
    monto_1 = monto_total if num_cuotas == 1 else valor_cuota
    texto = descripcion if num_cuotas == 1 else f"{descripcion} (cuota 1/{num_cuotas})"
    db.session.add(Movimiento(fecha=fecha, monto=monto_1, descripcion=texto, tipo="gasto",
                              categoria_id=categoria.id, tarjeta_id=tarjeta.id, compra_tarjeta_id=compra.id, mes=mes))
    if confirmar:
        db.session.commit()
    else:
        db.session.flush()
    cargos = cargos_de(compra)
    excede = num_cuotas == 1 and bool(tarjeta.cupo_total) and cupo_previo["disponible_estimado"] < monto_total
    return ResultadoCompra(compra, cargos[0] if cargos else None, excede)


def eliminar_compra(compra: CompraTarjeta) -> None:
    """Borra la compra (o avance) y los movimientos que generó."""
    for mov in Movimiento.query.filter_by(compra_tarjeta_id=compra.id).all():
        db.session.delete(mov)
    db.session.delete(compra)
    db.session.commit()


# --- resumen de una tarjeta -------------------------------------------------------------------

@dataclass
class FilaContado:
    compra: CompraTarjeta
    pagado: int                      # parte de esta compra cubierta por los pagos del ciclo

    @property
    def pendiente(self) -> int:
        return self.compra.monto_total - self.pagado


@dataclass
class FilaCaducada:
    """Compra al contado que no se pagó antes del cierre: ya va en el estado de cuenta (se limpia al pagar la facturación)."""
    compra: CompraTarjeta
    pendiente: int


@dataclass
class FilaCuotas:
    """Una compra en cuotas y los meses en que se factura cada cuota (según el día de cierre)."""
    compra: CompraTarjeta
    cargos: list                      # [calc.Cargo]: cada cuota con el periodo en que se factura
    hoy: date

    @property
    def facturadas(self) -> int:
        return sum(1 for c in self.cargos if c.periodo.hasta < self.hoy)

    @property
    def primer_mes(self) -> str:
        return self.cargos[0].periodo.mes

    @property
    def ultimo_mes(self) -> str:
        return self.cargos[-1].periodo.mes


@dataclass
class ResumenTarjeta:
    tarjeta: TarjetaCredito
    cupo: dict
    sin_cierre: bool                  # la tarjeta no tiene día de cierre
    cierre: date | None = None        # próximo cierre
    dias_para_cierre: int | None = None
    desde: date | None = None         # inicio del ciclo actual (día siguiente al último cierre)
    contado: list[FilaContado] = field(default_factory=list)   # compras al contado del ciclo, de la más antigua a la más nueva
    total_contado: int = 0
    pagado: int = 0                   # pagos de la tarjeta hechos en el ciclo
    por_pagar: int = 0                # lo que falta pagar de lo contado, antes del cierre
    estado_anterior: int = 0          # lo contado en el ciclo anterior que aún no pagas (ya está en tu estado de cuenta)
    cierre_anterior: date | None = None
    caducados: list[FilaCaducada] = field(default_factory=list)  # contado sin pagar de ciclos cerrados, sin facturación pagada después
    pagos: list = field(default_factory=list)                    # últimos pagos de la tarjeta (más reciente primero)
    cuotas: list = field(default_factory=list)          # compras en cuotas con cuotas por facturar (solo informativo)
    cuotas_por_mes: list = field(default_factory=list)  # [{mes, total, items}] de los próximos cierres

    @property
    def hay_aviso(self) -> bool:
        """Hay contado por pagar y el cierre está cerca."""
        return self.por_pagar > 0 and self.dias_para_cierre is not None and self.dias_para_cierre <= DIAS_AVISO_CIERRE


def _cupo_bruto(tarjeta: TarjetaCredito) -> int:
    contado = db.session.query(func.sum(CompraTarjeta.monto_total)).filter(
        CompraTarjeta.tarjeta_id == tarjeta.id, CompraTarjeta.num_cuotas == 1).scalar() or 0
    pagos = db.session.query(func.sum(Movimiento.monto)).filter(
        Movimiento.tarjeta_id == tarjeta.id, Movimiento.tipo == "pago_tarjeta").scalar() or 0
    return (tarjeta.cupo_utilizado_inicial or 0) + contado - pagos


def resumen_cupo(tarjeta: TarjetaCredito, hoy: date | None = None) -> dict:
    """Cupo total / utilizado / disponible. El utilizado parte de lo que tú escribes y se mueve solo con compras al contado y pagos."""
    utilizado = max(0, _cupo_bruto(tarjeta))
    return {"total": tarjeta.cupo_total, "utilizado_estimado": utilizado, "disponible_estimado": tarjeta.cupo_total - utilizado}


def fijar_cupo(tarjeta: TarjetaCredito, cupo_total: int, utilizado: int) -> None:
    """El cupo utilizado que escribes es el de HOY: se ajusta la deuda inicial para que coincida con lo que ya está registrado."""
    if cupo_total < 0 or utilizado < 0:
        raise ErrorNegocio("Los cupos no pueden ser negativos.")
    tarjeta.cupo_utilizado_inicial = (tarjeta.cupo_utilizado_inicial or 0) + utilizado - _cupo_bruto(tarjeta)
    tarjeta.cupo_total = cupo_total
    db.session.commit()


def resumen_tarjeta(tarjeta: TarjetaCredito, hoy: date) -> ResumenTarjeta:
    """Ficha de la tarjeta y detalle de lo comprado al CONTADO en el ciclo actual (desde el último cierre): es lo que conviene
    pagar antes del cierre para que no se facture. Las compras en cuotas no entran aquí."""
    cupo = resumen_cupo(tarjeta, hoy)
    if not tarjeta.dia_cierre:
        return ResumenTarjeta(tarjeta, cupo, sin_cierre=True)
    ciclo = calc.periodos_por_cierre(tarjeta.dia_cierre, hoy, hoy)[0]
    compras = (CompraTarjeta.query
               .filter(CompraTarjeta.tarjeta_id == tarjeta.id, CompraTarjeta.tipo == "compra", CompraTarjeta.num_cuotas == 1,
                       CompraTarjeta.fecha >= ciclo.desde, CompraTarjeta.fecha <= hoy)
               .order_by(CompraTarjeta.fecha, CompraTarjeta.id).all())
    # Solo los pagos «anticipados» cubren compras registradas (lo más antiguo primero). Un pago de facturación no cubre compras:
    # paga el estado de cuenta y limpia los caducados (lo contado en ciclos ya cerrados) que quedaron antes de él.
    todas = (CompraTarjeta.query
             .filter(CompraTarjeta.tarjeta_id == tarjeta.id, CompraTarjeta.tipo == "compra", CompraTarjeta.num_cuotas == 1,
                     CompraTarjeta.fecha <= hoy)
             .order_by(CompraTarjeta.fecha, CompraTarjeta.id).all())
    pagos_t = (Movimiento.query.filter(Movimiento.tarjeta_id == tarjeta.id, Movimiento.tipo == "pago_tarjeta")
               .order_by(Movimiento.fecha, Movimiento.id).all())
    fechas_factura = [m.fecha for m in pagos_t if m.tipo_pago == "facturacion"]
    periodos = calc.periodos_por_cierre(tarjeta.dia_cierre, min([c.fecha for c in todas] + [ciclo.desde]), hoy)
    cierre_de = lambda f: next(p.hasta for p in periodos if p.hasta >= f)
    # una compra queda limpia si, después de cerrar su ciclo, hubo un pago de facturación
    limpia = lambda c: cierre_de(c.fecha) < ciclo.desde and any(f > cierre_de(c.fecha) for f in fechas_factura)
    restante = {c.id: c.monto_total for c in todas}
    for m in pagos_t:
        if m.tipo_pago == "facturacion":
            continue
        resto = m.monto
        for c in todas:
            if resto == 0:
                break
            if restante[c.id] == 0 or limpia(c) or c.fecha > m.fecha:
                continue
            usado = min(resto, restante[c.id])
            restante[c.id] -= usado
            resto -= usado
    caducados = [FilaCaducada(c, restante[c.id]) for c in todas
                 if c.fecha < ciclo.desde and restante[c.id] > 0 and not limpia(c)]
    estado_anterior = sum(f.pendiente for f in caducados)
    dia_previo = ciclo.desde - timedelta(days=1)
    previo = calc.periodos_por_cierre(tarjeta.dia_cierre, dia_previo, dia_previo)[0]
    filas = [FilaContado(c, c.monto_total - restante[c.id]) for c in compras]
    pagado = sum(f.pagado for f in filas)
    total = sum(c.monto_total for c in compras)
    cuotas, por_mes = _cuotas_informativas(tarjeta, hoy)
    return ResumenTarjeta(
        tarjeta, cupo, sin_cierre=False, cierre=ciclo.hasta, dias_para_cierre=calc.dias_para(ciclo.hasta, hoy),
        desde=ciclo.desde, contado=filas, total_contado=total, pagado=pagado, por_pagar=max(0, total - pagado),
        estado_anterior=estado_anterior, cierre_anterior=previo.hasta, caducados=caducados,
        pagos=list(reversed(pagos_t))[:10],
        cuotas=cuotas, cuotas_por_mes=por_mes)


def _cuotas_informativas(tarjeta: TarjetaCredito, hoy: date):
    """Compras en cuotas con alguna cuota todavía por facturar, y el total de cuotas que cae en cada cierre futuro.

    Una cuota se factura en el primer cierre igual o posterior a la compra; las siguientes, en los cierres que vienen."""
    _, con_cargos = cargos_de_tarjeta(tarjeta, hoy - timedelta(days=100), calc.sumar_meses(hoy, 13))
    filas, por_mes = [], {}
    for compra, cargos in con_cargos:
        if compra.num_cuotas < 2 or not cargos or cargos[-1].periodo.hasta < hoy:
            continue
        filas.append(FilaCuotas(compra, cargos, hoy))
        for c in cargos:
            if c.periodo.hasta >= hoy:
                mes = por_mes.setdefault(c.periodo.mes, {"mes": c.periodo.mes, "total": 0, "items": []})
                mes["total"] += c.monto
                mes["items"].append((compra.descripcion, c.n, c.de, c.monto))
    filas.sort(key=lambda f: (f.cargos[0].periodo.hasta, f.compra.id))
    return filas, sorted(por_mes.values(), key=lambda m: m["mes"])


# --- pagos ------------------------------------------------------------------------------------

TIPOS_PAGO = {"anticipado": "Pago anticipado de compras", "facturacion": "Monto de facturación"}


def registrar_pago(tarjeta: TarjetaCredito, cuenta: Cuenta, monto: int, fecha: date, mes: str | None = None,
                   tipo_pago: str = "anticipado") -> Movimiento:
    """Pago de la tarjeta desde una cuenta: baja el saldo de la cuenta y la deuda.

    «anticipado» cubre compras ya registradas (pasan de «por pagar» a gastado). «facturacion» paga el estado de cuenta:
    es plata que sale este mes y limpia la lista de caducados."""
    if monto <= 0:
        raise ErrorNegocio("El monto debe ser mayor a 0.")
    if tipo_pago not in TIPOS_PAGO:
        raise ErrorNegocio("Elige qué estás pagando: monto de facturación o pago anticipado de compras.")
    etiqueta = "facturación" if tipo_pago == "facturacion" else "anticipado"
    mov = Movimiento(fecha=fecha, monto=monto, descripcion=f"Pago {etiqueta} tarjeta {tarjeta.nombre}", tipo="pago_tarjeta",
                     cuenta_id=cuenta.id, tarjeta_id=tarjeta.id, mes=mes, tipo_pago=tipo_pago)
    db.session.add(mov)
    db.session.commit()
    return mov


# --- aporte al disponible del mes -------------------------------------------------------------

@dataclass
class TarjetasDelMes:
    """Lo que las tarjetas aportan al disponible de un mes (solo lo comprado al contado).

    Comprar al contado con tarjeta NO es dinero que salió: queda como «por pagar con tarjeta» (comprometido) y baja el disponible
    de inmediato. Al pagar la tarjeta ese monto pasa de «por pagar» a «gastado» y el disponible no cambia."""
    cargos: int = 0               # comprado al contado con tarjeta en el mes
    por_pagar: int = 0            # parte de eso que aún no pagas (comprometido)
    pagado: int = 0               # pagos de tarjeta que pesan este mes: pasan de «por pagar» a «gastado»
    liberado: int = 0             # pagos de compras de meses anteriores (ya se descontaron cuando se compraron)


def cargos_y_pagos(tarjeta: TarjetaCredito, hoy: date):
    """(cargos, pagos) de una tarjeta, como hechos (fecha, orden, monto).

    Cargos = gastos al contado con la tarjeta, el día en que ocurrieron, mientras su ciclo no haya cerrado. Las compras en
    cuotas no son cargos: son informativas."""
    cargos: list[calc.Hecho] = [
        (m.fecha, m.id, m.monto)
        for m in (Movimiento.query.outerjoin(CompraTarjeta, CompraTarjeta.id == Movimiento.compra_tarjeta_id)
                  .filter(Movimiento.tarjeta_id == tarjeta.id, Movimiento.tipo == "gasto",
                          db.or_(CompraTarjeta.id.is_(None), CompraTarjeta.num_cuotas == 1)).all())]
    if tarjeta.dia_cierre and cargos:
        # Lo contado que no pagaste antes del cierre ya pasó al estado de cuenta (se paga el mes siguiente): deja de ser
        # «por pagar» y de bajar el disponible; cuando lo pagues será plata nueva que sale ese mes.
        periodos = calc.periodos_por_cierre(tarjeta.dia_cierre, min(c[0] for c in cargos), hoy)
        cargos = [c for c in cargos if next(p.hasta for p in periodos if p.hasta >= c[0]) >= hoy]
    pagos: list[calc.Hecho] = [(m.fecha, m.id, m.monto)
                               for m in Movimiento.query.filter_by(tarjeta_id=tarjeta.id, tipo="pago_tarjeta").all()
                               if m.tipo_pago != "facturacion"]
    return cargos, pagos


def tarjetas_del_mes(mes: str, hoy: date) -> TarjetasDelMes:
    resultado = TarjetasDelMes()
    for tarjeta in TarjetaCredito.query.filter_by(activa=True).all():
        cargos, pagos = cargos_y_pagos(tarjeta, hoy)
        # Un pago cubre lo que ya habías registrado (lo más antiguo primero); lo que sobra, por ejemplo las cuotas del estado
        # de cuenta, es plata nueva que sale y sí baja el disponible.
        meses = {(m.fecha, m.id): m.mes for m in Movimiento.query.filter(
            Movimiento.tarjeta_id == tarjeta.id, Movimiento.mes.isnot(None)).all()}
        a = calc.aplicar_pagos(cargos, pagos, mes, meses)
        resultado.cargos += a.cargos
        resultado.por_pagar += a.por_pagar
        resultado.pagado += a.gastado
        resultado.liberado += a.liberado
        # el pago de facturación es plata que sale en el mes que afecta: baja el disponible
        resultado.pagado += sum(m.monto for m in Movimiento.query.filter_by(
            tarjeta_id=tarjeta.id, tipo="pago_tarjeta", tipo_pago="facturacion").all() if m.mes_asignado == mes)
    return resultado


def partidas_del_mes(mes: str, hoy: date) -> dict:
    """Las partidas de tarjeta que forman «gastado» y «por pagar» del mes (las mismas que suma `tarjetas_del_mes`).

    Devuelve {"gastado": [...], "por_pagar": [...]}; cada partida es un dict con fecha, descripcion, mes, monto, tarjeta."""
    gastado, por_pagar = [], []
    for tarjeta in TarjetaCredito.query.filter_by(activa=True).all():
        cargos, pagos = cargos_y_pagos(tarjeta, hoy)
        movs = {m.id: m for m in Movimiento.query.filter(Movimiento.tarjeta_id == tarjeta.id).all()}
        meses = {(m.fecha, m.id): m.mes for m in movs.values() if m.mes is not None}
        _, det = calc.aplicar_pagos_detallado(cargos, pagos, mes, meses)
        for fecha_p, orden_p, _fc, orden_c, monto in det.cubierto:
            pago, compra = movs[orden_p], movs[orden_c]
            gastado.append({"fecha": fecha_p, "descripcion": f"{pago.descripcion} (cubre «{compra.descripcion}»)",
                            "mes": pago.mes_asignado, "monto": monto, "tarjeta": tarjeta.nombre})
        for fecha_p, orden_p, monto in det.exceso:
            pago = movs[orden_p]
            gastado.append({"fecha": fecha_p, "descripcion": f"{pago.descripcion} (deuda anterior o sin registrar)",
                            "mes": pago.mes_asignado, "monto": monto, "tarjeta": tarjeta.nombre})
        for m in movs.values():
            if m.tipo == "pago_tarjeta" and m.tipo_pago == "facturacion" and m.mes_asignado == mes:
                gastado.append({"fecha": m.fecha, "descripcion": m.descripcion, "mes": m.mes_asignado,
                                "monto": m.monto, "tarjeta": tarjeta.nombre})
        for fecha_c, orden_c, monto in det.por_pagar:
            c = movs[orden_c]
            por_pagar.append({"fecha": fecha_c, "descripcion": c.descripcion, "mes": c.mes_asignado,
                              "monto": monto, "tarjeta": tarjeta.nombre})
    return {"gastado": gastado, "por_pagar": por_pagar}


def explicar_pago(antes: TarjetasDelMes, despues: TarjetasDelMes) -> list[str]:
    """Dice, con palabras simples, a dónde fue un pago de tarjeta y si cambió el disponible del mes.

    Los pagos se aplican a la deuda más antigua primero, así que un pago puede cubrir deuda de meses anteriores
    (ya descontada, no cambia nada) en vez de la compra que uno tiene en mente."""
    pasa = antes.por_pagar - despues.por_pagar                       # de «por pagar» a «gastado»
    nuevo = (despues.pagado - antes.pagado) - pasa                   # deuda anterior a la app o sin registrar
    liberado = despues.liberado - antes.liberado                     # deuda de meses anteriores
    avisos = []
    if pasa > 0:
        avisos.append(f"{clp(pasa)} pasaron de «por pagar con tarjeta» a gastado: tu disponible no cambia.")
    if liberado > 0:
        avisos.append(f"{clp(liberado)} cubrieron compras de meses anteriores que ya habías descontado entonces: tu disponible no cambia.")
    if nuevo > 0:
        avisos.append(f"{clp(nuevo)} corresponden a deuda anterior a la app o no registrada, que no estaba descontada: "
                      "ese monto sí baja tu disponible de este mes.")
    return avisos
