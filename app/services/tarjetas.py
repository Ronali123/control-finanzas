"""Tarjetas de crédito: compras (contado y cuotas), avances, pagos y resúmenes. Sin intereses ni estados de cuenta.

Usa la base de datos pero no depende de Flask. Los cálculos puros están en tarjetas_calculo.py.

Para qué sirve: avisarte cuánto pagar ANTES del cierre para que lo comprado no se facture (la tarjeta solo tiene su día de cierre).

Cómo se cuenta cada cosa (sin doble conteo):
- Una compra con tarjeta NO es dinero que salió: queda como «por pagar con tarjeta» (comprometido) y baja el disponible
  de inmediato. La compra al contado y la 1.ª cuota cuentan en el mes de la compra; las cuotas 2, 3... en el mes en que se facturan.
- Al pagar la tarjeta, ese monto pasa de «por pagar» a «gastado» y el disponible no cambia. Cada pago cubre solo lo que ya
  habías registrado cuando pagaste, lo más antiguo primero: lo de meses anteriores ya se descontó entonces. Lo que sobra
  (p. ej. la deuda que ya tenías antes de usar la app) es plata nueva que sale y sí baja el disponible.
- Un avance NO es gasto ni ingreso: el dinero entra a una cuenta y sus cuotas son «por pagar» en el mes en que se facturan.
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
                     num_cuotas: int = 1, valor_cuota: int = 0) -> ResultadoCompra:
    """Registra una compra con tarjeta: contado (num_cuotas=1) o en cuotas. Crea el gasto de hoy (contado o primera cuota)."""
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
                              categoria_id=categoria.id, tarjeta_id=tarjeta.id, compra_tarjeta_id=compra.id))
    db.session.commit()
    cargos = cargos_de(compra)
    excede = bool(tarjeta.cupo_total) and cupo_previo["disponible_estimado"] < monto_total
    return ResultadoCompra(compra, cargos[0] if cargos else None, excede)


def registrar_avance(tarjeta: TarjetaCredito, fecha: date, monto: int, cuenta_destino: Cuenta,
                     num_cuotas: int = 1, valor_cuota: int = 0) -> CompraTarjeta:
    """Avance en efectivo: el dinero entra a `cuenta_destino` (ni gasto ni ingreso) y se paga en cuotas."""
    valor_cuota = _validar_cuotas(monto, num_cuotas, valor_cuota)
    avance = CompraTarjeta(tarjeta_id=tarjeta.id, fecha=fecha, descripcion="Avance en efectivo", tipo="avance",
                           monto_total=monto, num_cuotas=num_cuotas, valor_cuota=valor_cuota,
                           con_interes=False, cuenta_destino_id=cuenta_destino.id)
    db.session.add(avance)
    db.session.flush()
    db.session.add(Movimiento(fecha=fecha, monto=monto, descripcion=f"Avance {tarjeta.nombre}", tipo="avance",
                              cuenta_id=cuenta_destino.id, tarjeta_id=tarjeta.id, compra_tarjeta_id=avance.id))
    db.session.commit()
    return avance


def eliminar_compra(compra: CompraTarjeta) -> None:
    """Borra la compra (o avance) y los movimientos que generó."""
    for mov in Movimiento.query.filter_by(compra_tarjeta_id=compra.id).all():
        db.session.delete(mov)
    db.session.delete(compra)
    db.session.commit()


# --- resumen de una tarjeta -------------------------------------------------------------------

@dataclass
class FilaPeriodo:
    periodo: calc.Periodo
    clase: str                       # 'cerrado' | 'en_curso' | 'proximo'
    cargos: int                      # compras y cuotas que se facturan en el periodo
    pendiente: int                   # parte que aún no pagas
    dias_para_cierre: int

    @property
    def pagado(self) -> int:
        return self.cargos - self.pendiente


@dataclass
class ResumenTarjeta:
    tarjeta: TarjetaCredito
    filas: list[FilaPeriodo]
    por_pagar_cerrados: int           # periodos ya cerrados con saldo sin pagar
    acumulado_en_curso: int           # lo del periodo en curso que aún no pagas
    total_para_pagar: int             # cerrados + en curso: pagándolo antes del cierre no se factura nada
    cierre: date | None               # próximo cierre
    dias_para_cierre: int | None
    cupo: dict
    sin_cierre: bool                  # la tarjeta no tiene día de cierre
    proyeccion: list[dict] = field(default_factory=list)
    compras: list = field(default_factory=list)

    @property
    def en_curso(self) -> FilaPeriodo | None:
        return next((f for f in self.filas if f.clase == "en_curso"), None)

    @property
    def hay_aviso(self) -> bool:
        """Hay algo por pagar y el cierre está cerca (o ya hay periodos cerrados con saldo)."""
        return self.total_para_pagar > 0 and (self.por_pagar_cerrados > 0 or (
            self.dias_para_cierre is not None and self.dias_para_cierre <= DIAS_AVISO_CIERRE))


def resumen_cupo(tarjeta: TarjetaCredito, hoy: date | None = None) -> dict:
    """Cupo total / utilizado / disponible, estimado por la app."""
    suma = lambda tipo: db.session.query(func.sum(CompraTarjeta.monto_total)).filter(
        CompraTarjeta.tarjeta_id == tarjeta.id, CompraTarjeta.tipo == tipo).scalar() or 0
    pagos = db.session.query(func.sum(Movimiento.monto)).filter(
        Movimiento.tarjeta_id == tarjeta.id, Movimiento.tipo == "pago_tarjeta").scalar() or 0
    utilizado = calc.cupo_utilizado_estimado(tarjeta.cupo_utilizado_inicial or 0, suma("compra"), suma("avance"), pagos)
    return {"total": tarjeta.cupo_total, "utilizado_estimado": utilizado, "disponible_estimado": tarjeta.cupo_total - utilizado}


def resumen_tarjeta(tarjeta: TarjetaCredito, hoy: date) -> ResumenTarjeta:
    periodos, con_cargos = cargos_de_tarjeta(tarjeta, hoy - timedelta(days=100), calc.sumar_meses(hoy, 13))
    cargos, pagos, _ = cargos_y_pagos(tarjeta, hoy)
    pendiente = calc.pendiente_por_periodo(cargos, pagos)
    total_por_periodo: dict[date, int] = {}
    for _, _, monto, hasta in cargos:
        total_por_periodo[hasta] = total_por_periodo.get(hasta, 0) + monto

    filas = []
    for p in periodos:
        clase = "cerrado" if p.hasta < hoy else ("en_curso" if p.desde <= hoy else "proximo")
        filas.append(FilaPeriodo(p, clase, total_por_periodo.get(p.hasta, 0), pendiente.get(p.hasta, 0),
                                 calc.dias_para(p.hasta, hoy)))
    cerrados = [f for f in filas if f.clase == "cerrado" and f.cargos][-3:]
    en_curso = next((f for f in filas if f.clase == "en_curso"), None)
    proximo = next((f for f in filas if f.clase == "proximo"), None)

    por_pagar = sum(f.pendiente for f in filas if f.clase == "cerrado")
    acumulado = en_curso.pendiente if en_curso else 0

    # proyección de cuotas de los próximos 12 meses (solo compras en cuotas y avances)
    por_mes: dict[str, dict] = {}
    for compra, lista in con_cargos:
        for c in lista:
            if (c.de > 1 or compra.tipo == "avance") and c.periodo.hasta >= hoy:
                fila = por_mes.setdefault(c.periodo.mes, {"mes": c.periodo.mes, "total": 0, "items": []})
                fila["total"] += c.monto
                fila["items"].append((compra.descripcion, c.n, c.de, c.monto))
    proyeccion = sorted(por_mes.values(), key=lambda f: f["mes"])[:12]

    compras = sorted(tarjeta.compras, key=lambda c: (c.fecha, c.id), reverse=True)[:30]
    return ResumenTarjeta(
        tarjeta=tarjeta, filas=cerrados + [f for f in (en_curso, proximo) if f], por_pagar_cerrados=por_pagar,
        acumulado_en_curso=acumulado, total_para_pagar=por_pagar + acumulado,
        cierre=en_curso.periodo.hasta if en_curso else None,
        dias_para_cierre=en_curso.dias_para_cierre if en_curso else None,
        cupo=resumen_cupo(tarjeta, hoy), sin_cierre=not tarjeta.dia_cierre, proyeccion=proyeccion, compras=compras)


# --- pagos ------------------------------------------------------------------------------------

def registrar_pago(tarjeta: TarjetaCredito, cuenta: Cuenta, monto: int, fecha: date) -> Movimiento:
    """Pago de la tarjeta desde una cuenta. No es gasto: baja el saldo de la cuenta y la deuda."""
    if monto <= 0:
        raise ErrorNegocio("El monto debe ser mayor a 0.")
    mov = Movimiento(fecha=fecha, monto=monto, descripcion=f"Pago tarjeta {tarjeta.nombre}", tipo="pago_tarjeta",
                     cuenta_id=cuenta.id, tarjeta_id=tarjeta.id)
    db.session.add(mov)
    db.session.commit()
    return mov


def pendiente_a_regularizar(tarjeta: TarjetaCredito, corte: date, hoy: date) -> int:
    """Cuánto de lo facturado hasta `corte` figura sin pagar en la app (por ejemplo, cuotas que pagaste antes de usarla)."""
    cargos, pagos, _ = cargos_y_pagos(tarjeta, hoy)
    return calc.pendiente_hasta([c[:3] for c in cargos], pagos, corte)


def cierre_anterior(tarjeta: TarjetaCredito, hoy: date) -> date | None:
    """Último cierre ya pasado: el corte que se propone al regularizar."""
    cerrados = [p.hasta for p in periodos_para(tarjeta, hoy - timedelta(days=40), hoy) if p.hasta < hoy]
    return cerrados[-1] if cerrados else None


def regularizar_hasta(tarjeta: TarjetaCredito, corte: date, hoy: date) -> Movimiento | None:
    """Marca como pagado, SIN tocar ninguna cuenta, todo lo facturado hasta `corte` que ya pagaste antes de usar la app.

    Crea un pago de tarjeta sin cuenta fechado en `corte`: la deuda baja pero ningún saldo cambia (ya era el real) y, como
    es de un mes anterior, tampoco altera el disponible del mes en curso. Devuelve None si no había nada por regularizar."""
    monto = pendiente_a_regularizar(tarjeta, corte, hoy)
    if monto <= 0:
        return None
    mov = Movimiento(fecha=corte, monto=monto, tipo="pago_tarjeta", tarjeta_id=tarjeta.id, cuenta_id=None,
                     descripcion=f"Regularización {tarjeta.nombre}: pagado antes de usar la app (hasta el {corte:%d/%m/%Y})")
    db.session.add(mov)
    db.session.commit()
    return mov


# --- aporte al disponible del mes -------------------------------------------------------------

@dataclass
class TarjetasDelMes:
    """Lo que las tarjetas aportan al disponible de un mes.

    Comprar con tarjeta NO es dinero que salió: queda como «por pagar con tarjeta» (comprometido) y baja el disponible
    de inmediato. Al pagar la tarjeta ese monto pasa de «por pagar» a «gastado» y el disponible no cambia."""
    cargos: int = 0               # comprado/facturado con tarjeta en el mes
    por_pagar: int = 0            # parte de esos cargos que aún no pagas (comprometido)
    pagado: int = 0               # pagos de tarjeta que pesan este mes: pasan de «por pagar» a «gastado»
    liberado: int = 0             # pagos de deudas de meses anteriores (ya se descontaron cuando se compró)
    por_categoria: dict = field(default_factory=dict)  # cuotas ya facturadas por categoría (para la torta)


def cargos_y_pagos(tarjeta: TarjetaCredito, hoy: date):
    """(cargos, pagos, cargos_por_compra) de una tarjeta, como hechos con fecha y orden.

    Cargos = gastos con la tarjeta ya registrados (compra al contado, 1.ª cuota) el día en que ocurrieron + cuotas 2, 3... y
    cuotas de avances, el día del cierre en que se facturan; cada uno lleva además el cierre de su periodo."""
    periodos, con_cargos = cargos_de_tarjeta(tarjeta, hoy - timedelta(days=40), calc.sumar_meses(hoy, 2))
    cierre_de = lambda f: next((p.hasta for p in periodos if p.hasta >= f), f)
    cargos: list[tuple] = [(m.fecha, m.id, m.monto, cierre_de(m.fecha))
                           for m in Movimiento.query.filter_by(tarjeta_id=tarjeta.id, tipo="gasto").all()]
    for compra, lista in con_cargos:
        for c in lista:
            if compra.tipo == "avance" or c.n >= 2:
                cargos.append((c.periodo.hasta, 0, c.monto, c.periodo.hasta))
    pagos: list[calc.Hecho] = [(m.fecha, m.id, m.monto)
                               for m in Movimiento.query.filter_by(tarjeta_id=tarjeta.id, tipo="pago_tarjeta").all()]
    return cargos, pagos, con_cargos


def tarjetas_del_mes(mes: str, hoy: date) -> TarjetasDelMes:
    resultado = TarjetasDelMes()
    for tarjeta in TarjetaCredito.query.filter_by(activa=True).all():
        cargos, pagos, con_cargos = cargos_y_pagos(tarjeta, hoy)
        # Un pago cubre lo que ya habías registrado (lo más antiguo primero); lo que sobra, por ejemplo la deuda que ya
        # tenías antes de usar la app, es plata nueva que sale y sí baja el disponible.
        a = calc.aplicar_pagos([c[:3] for c in cargos], pagos, mes)
        resultado.cargos += a.cargos
        resultado.por_pagar += a.por_pagar
        resultado.pagado += a.gastado
        resultado.liberado += a.liberado
        # torta por categoría: las cuotas 2, 3... ya facturadas este mes (el resto ya está como movimiento)
        for compra, lista in con_cargos:
            if compra.tipo == "avance":
                continue
            for c in lista:
                if c.n >= 2 and c.periodo.mes == mes and c.periodo.hasta <= hoy:
                    if compra.categoria_id and c.monto:
                        resultado.por_categoria[compra.categoria_id] = resultado.por_categoria.get(compra.categoria_id, 0) + c.monto
    return resultado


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
