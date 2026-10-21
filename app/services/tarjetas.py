"""Tarjetas de crédito: compras (contado y cuotas), avances, pagos, estados de cuenta y resúmenes.

Usa la base de datos pero no depende de Flask. Los cálculos puros están en tarjetas_calculo.py.

Cómo se cuenta cada cosa (sin doble conteo):
- Una compra con tarjeta NO es dinero que salió: queda como «por pagar con tarjeta» (comprometido) y baja el disponible
  de inmediato. La compra al contado y la 1.ª cuota cuentan en el mes de la compra; las cuotas 2, 3... en el mes en que se facturan.
- Al pagar la tarjeta, ese monto pasa de «por pagar» a «gastado» y el disponible no cambia. Cada pago cubre solo lo que ya
  habías registrado cuando pagaste, lo más antiguo primero: lo de meses anteriores ya se descontó entonces. Lo que sobra
  (p. ej. la deuda que ya tenías antes de usar la app) es plata nueva que sale y sí baja el disponible.
- La parte de interés de una compra con interés, y los intereses y comisiones del estado de cuenta, van a «Costos financieros».
- Un avance NO es gasto ni ingreso: el dinero entra a una cuenta y sus cuotas son «por pagar» en el mes en que se facturan.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func

from ..db import db
from ..models import Categoria, CompraTarjeta, Cuenta, EstadoCuentaTarjeta, Movimiento, TarjetaCredito
from . import tarjetas_calculo as calc
from .fechas import mes_clave
from .formato import clp
from .programados import ErrorNegocio

MAX_CUOTAS = 60


# --- periodos ---------------------------------------------------------------------------------

def categoria_costos_financieros() -> Categoria:
    cat = Categoria.query.filter_by(nombre="Costos financieros", tipo="gasto").first()
    if cat is None:
        cat = Categoria(nombre="Costos financieros", tipo="gasto", color="#64748b", icono="🏦")
        db.session.add(cat)
        db.session.flush()
    return cat


def periodos_reales(tarjeta_id: int) -> list[calc.Periodo]:
    estados = EstadoCuentaTarjeta.query.filter_by(tarjeta_id=tarjeta_id).order_by(EstadoCuentaTarjeta.fecha_cierre).all()
    return [calc.Periodo(e.fecha_inicio, e.fecha_cierre, e.fecha_vencimiento, False, e.id) for e in estados]


def periodos_para(tarjeta: TarjetaCredito, fecha_min: date, fecha_max: date) -> list[calc.Periodo]:
    """Periodos reales cargados + estimados que faltan para cubrir el rango."""
    return calc.extender_periodos(periodos_reales(tarjeta.id), fecha_min, fecha_max,
                                  tarjeta.dia_cierre, tarjeta.dia_vencimiento)


def _fecha_fin_cargos(compra: CompraTarjeta) -> date:
    return calc.sumar_meses(compra.fecha, max(1, compra.num_cuotas) + 1)


def cargos_de(compra: CompraTarjeta, periodos: list[calc.Periodo] | None = None) -> list[calc.Cargo]:
    """Cargos (contado o cuotas) de una compra repartidos en periodos de facturación."""
    if periodos is None:
        periodos = periodos_para(compra.tarjeta, compra.fecha, _fecha_fin_cargos(compra))
    return calc.asignar_cargos(compra.fecha, compra.monto_total, compra.num_cuotas, compra.valor_cuota,
                               compra.con_interes, periodos)


def cargos_de_tarjeta(tarjeta: TarjetaCredito, fecha_min: date, fecha_max: date):
    """[(compra, [cargos])] de todas las compras de la tarjeta, con UNA misma lista de periodos para todas."""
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
    if valor_cuota <= 0:
        raise ErrorNegocio("Indica el valor de la cuota.")
    return valor_cuota


def registrar_compra(tarjeta: TarjetaCredito, fecha: date, descripcion: str, categoria: Categoria, monto_total: int,
                     num_cuotas: int = 1, valor_cuota: int = 0, con_interes: bool = False) -> ResultadoCompra:
    """Registra una compra con tarjeta: contado (num_cuotas=1) o en cuotas. Crea el gasto de hoy (contado o primera cuota)."""
    valor_cuota = _validar_cuotas(monto_total, num_cuotas, valor_cuota)
    # si las cuotas suman claramente más que el precio, hay interés aunque no se haya marcado
    con_interes = num_cuotas > 1 and (con_interes or valor_cuota * num_cuotas - monto_total > num_cuotas)
    cupo_previo = resumen_cupo(tarjeta)
    compra = CompraTarjeta(tarjeta_id=tarjeta.id, fecha=fecha, descripcion=descripcion, categoria_id=categoria.id,
                           tipo="compra", monto_total=monto_total, num_cuotas=num_cuotas, valor_cuota=valor_cuota,
                           con_interes=con_interes)
    db.session.add(compra)
    db.session.flush()

    interes_total = calc.interes_total_de_compra(monto_total, num_cuotas, valor_cuota, con_interes)
    monto_1 = monto_total if num_cuotas == 1 else valor_cuota
    interes_1 = interes_total // num_cuotas if num_cuotas > 1 else 0
    texto = descripcion if num_cuotas == 1 else f"{descripcion} (cuota 1/{num_cuotas})"
    if monto_1 - interes_1 > 0:
        db.session.add(Movimiento(fecha=fecha, monto=monto_1 - interes_1, descripcion=texto, tipo="gasto",
                                  categoria_id=categoria.id, tarjeta_id=tarjeta.id, compra_tarjeta_id=compra.id))
    if interes_1 > 0:
        db.session.add(Movimiento(fecha=fecha, monto=interes_1, descripcion=f"Interés cuota 1/{num_cuotas}: {descripcion}",
                                  tipo="gasto", categoria_id=categoria_costos_financieros().id, tarjeta_id=tarjeta.id,
                                  compra_tarjeta_id=compra.id))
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
                           con_interes=valor_cuota * num_cuotas > monto, cuenta_destino_id=cuenta_destino.id)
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


# --- estados de cuenta ------------------------------------------------------------------------

def guardar_periodo(tarjeta: TarjetaCredito, desde: date, hasta: date, pagar_hasta: date,
                    estado: EstadoCuentaTarjeta | None = None) -> EstadoCuentaTarjeta:
    """Crea o corrige las fechas de un periodo de facturación."""
    if desde > hasta:
        raise ErrorNegocio("«Desde» no puede ser posterior a «hasta».")
    if pagar_hasta < hasta:
        raise ErrorNegocio("«Pagar hasta» no puede ser anterior al corte (hasta).")
    otros = EstadoCuentaTarjeta.query.filter(EstadoCuentaTarjeta.tarjeta_id == tarjeta.id)
    if estado is not None:
        otros = otros.filter(EstadoCuentaTarjeta.id != estado.id)
    for otro in otros.all():
        if desde <= otro.fecha_cierre and hasta >= otro.fecha_inicio:
            raise ErrorNegocio(f"Se solapa con el periodo {otro.fecha_inicio:%d/%m/%Y} – {otro.fecha_cierre:%d/%m/%Y}.")
    if estado is None:
        estado = EstadoCuentaTarjeta(tarjeta_id=tarjeta.id)
        db.session.add(estado)
    estado.fecha_inicio, estado.fecha_cierre, estado.fecha_vencimiento = desde, hasta, pagar_hasta
    db.session.commit()
    return estado


def guardar_datos_reales(estado: EstadoCuentaTarjeta, monto_facturado: int, pago_minimo: int | None, pago_total: int | None,
                         intereses: int, comisiones: int, cupo_utilizado: int | None, cupo_disponible: int | None) -> None:
    """Completa el estado con lo que dice el banco. Los intereses y comisiones son gasto en «Costos financieros»."""
    if pago_minimo is not None and pago_minimo > monto_facturado:
        raise ErrorNegocio("El pago mínimo no puede superar el monto facturado.")
    estado.monto_facturado, estado.pago_minimo, estado.pago_total = monto_facturado, pago_minimo, pago_total
    estado.intereses, estado.comisiones = intereses, comisiones
    estado.cupo_utilizado, estado.cupo_disponible = cupo_utilizado, cupo_disponible
    costos = intereses + comisiones
    mov = Movimiento.query.filter_by(estado_cuenta_id=estado.id, tipo="gasto").first()
    if costos > 0:
        if mov is None:
            mov = Movimiento(fecha=estado.fecha_cierre, tipo="gasto", tarjeta_id=estado.tarjeta_id, estado_cuenta_id=estado.id,
                             categoria_id=categoria_costos_financieros().id)
            db.session.add(mov)
        mov.monto = costos
        mov.descripcion = f"Intereses y comisiones {estado.tarjeta.nombre} ({estado.fecha_cierre:%m/%Y})"
    elif mov is not None:
        db.session.delete(mov)
    db.session.commit()


def borrar_datos_reales(estado: EstadoCuentaTarjeta) -> None:
    estado.monto_facturado = estado.pago_minimo = estado.pago_total = None
    estado.cupo_utilizado = estado.cupo_disponible = None
    estado.intereses = estado.comisiones = 0
    mov = Movimiento.query.filter_by(estado_cuenta_id=estado.id, tipo="gasto").first()
    if mov is not None:
        db.session.delete(mov)
    db.session.commit()


def eliminar_periodo(estado: EstadoCuentaTarjeta) -> None:
    for mov in Movimiento.query.filter_by(estado_cuenta_id=estado.id).all():
        if mov.tipo == "gasto":
            db.session.delete(mov)   # costos del estado
        else:
            mov.estado_cuenta_id = None  # los pagos se conservan, solo quedan sin periodo
    db.session.delete(estado)
    db.session.commit()


def pagado_en(estado_id: int | None) -> int:
    if estado_id is None:
        return 0
    return db.session.query(func.sum(Movimiento.monto)).filter(
        Movimiento.tipo == "pago_tarjeta", Movimiento.estado_cuenta_id == estado_id).scalar() or 0


# --- resumen de una tarjeta -------------------------------------------------------------------

@dataclass
class FilaPeriodo:
    periodo: calc.Periodo
    clase: str                       # 'cerrado' | 'en_curso' | 'proximo'
    estado: EstadoCuentaTarjeta | None
    estimacion: calc.Estimacion
    pagado: int
    dias_para_pagar: int

    @property
    def tiene_real(self) -> bool:
        return self.estado is not None and self.estado.monto_facturado is not None

    @property
    def facturado_usado(self) -> int:
        """Lo que se considera a pagar: el facturado real si ya lo cargaste; si no, la estimación."""
        return self.estado.monto_facturado if self.tiene_real else self.estimacion.total

    @property
    def pendiente(self) -> int:
        return max(0, self.facturado_usado - self.pagado)

    @property
    def diferencia(self) -> int | None:
        """Real - estimado (positivo: el banco facturó más de lo que estimó la app)."""
        return self.estado.monto_facturado - self.estimacion.total if self.tiene_real else None

    @property
    def vencido(self) -> bool:
        return self.clase == "cerrado" and self.dias_para_pagar < 0 and self.pendiente > 0


@dataclass
class ResumenTarjeta:
    tarjeta: TarjetaCredito
    filas: list[FilaPeriodo]
    por_pagar_cerrados: int           # facturado de estados ya cerrados que aún no pagas
    acumulado_en_curso: int           # compras/cuotas del periodo en curso (estimado)
    total_sin_intereses: int
    proximo_pago: FilaPeriodo | None  # el estado cerrado con saldo y vencimiento más cercano
    cupo: dict
    sin_periodos: bool
    falta_proximo: bool
    proyeccion: list[dict] = field(default_factory=list)
    compras: list = field(default_factory=list)
    costos: list = field(default_factory=list)

    @property
    def en_curso(self) -> FilaPeriodo | None:
        return next((f for f in self.filas if f.clase == "en_curso"), None)


def resumen_cupo(tarjeta: TarjetaCredito, hoy: date | None = None) -> dict:
    """Cupo total / utilizado / disponible: estimado por la app y, si lo cargaste, el último que informó el banco."""
    suma = lambda tipo: db.session.query(func.sum(CompraTarjeta.monto_total)).filter(
        CompraTarjeta.tarjeta_id == tarjeta.id, CompraTarjeta.tipo == tipo).scalar() or 0
    pagos = db.session.query(func.sum(Movimiento.monto)).filter(
        Movimiento.tarjeta_id == tarjeta.id, Movimiento.tipo == "pago_tarjeta").scalar() or 0
    utilizado = calc.cupo_utilizado_estimado(tarjeta.cupo_utilizado_inicial or 0, suma("compra"), suma("avance"), pagos)
    ultimo = (EstadoCuentaTarjeta.query.filter(EstadoCuentaTarjeta.tarjeta_id == tarjeta.id,
                                               EstadoCuentaTarjeta.cupo_utilizado.isnot(None))
              .order_by(EstadoCuentaTarjeta.fecha_cierre.desc()).first())
    return {
        "total": tarjeta.cupo_total, "utilizado_estimado": utilizado,
        "disponible_estimado": tarjeta.cupo_total - utilizado,
        "utilizado_banco": ultimo.cupo_utilizado if ultimo else None,
        "disponible_banco": ultimo.cupo_disponible if ultimo else None,
        "fecha_banco": ultimo.fecha_cierre if ultimo else None,
    }


def resumen_tarjeta(tarjeta: TarjetaCredito, hoy: date) -> ResumenTarjeta:
    periodos, con_cargos = cargos_de_tarjeta(tarjeta, hoy - timedelta(days=100), calc.sumar_meses(hoy, 13))
    estados = {e.id: e for e in EstadoCuentaTarjeta.query.filter_by(tarjeta_id=tarjeta.id).all()}
    tasa = tarjeta.tasa_interes_mensual

    # suma de lo que cae en cada periodo, separando compras (y cuotas) de avances
    compras_por_hasta: dict[date, int] = {}
    avances_por_hasta: dict[date, int] = {}
    for compra, cargos in con_cargos:
        destino = avances_por_hasta if compra.tipo == "avance" else compras_por_hasta
        for c in cargos:
            destino[c.periodo.hasta] = destino.get(c.periodo.hasta, 0) + c.monto

    # pagos de regularización (sin cuenta): lo pagado antes de usar la app; cubren los periodos ya cerrados, del más antiguo al más nuevo
    regularizado = db.session.query(func.sum(Movimiento.monto)).filter(
        Movimiento.tarjeta_id == tarjeta.id, Movimiento.tipo == "pago_tarjeta", Movimiento.cuenta_id.is_(None)).scalar() or 0

    filas, anterior = [], None
    for p in periodos:
        estado = estados.get(p.id) if p.id else None
        # lo que quedó sin pagar del estado anterior pasa a rotativo, solo si ya venció su fecha de pago
        previo = 0
        if anterior is not None and anterior.periodo.pagar_hasta < hoy:
            previo = calc.saldo_arrastrado(anterior.facturado_usado, anterior.pagado)
        est = calc.estimar_facturado(compras_por_hasta.get(p.hasta, 0), avances_por_hasta.get(p.hasta, 0), previo, tasa)
        clase = "cerrado" if p.hasta < hoy else ("en_curso" if p.desde <= hoy else "proximo")
        pagado = pagado_en(p.id)
        if regularizado and p.hasta < hoy:
            facturado = estado.monto_facturado if (estado is not None and estado.monto_facturado is not None) else est.total
            cubierto = min(regularizado, max(0, facturado - pagado))
            pagado += cubierto
            regularizado -= cubierto
        fila = FilaPeriodo(p, clase, estado, est, pagado, calc.dias_para(p.pagar_hasta, hoy))
        filas.append(fila)
        anterior = fila

    # de los periodos ya cerrados solo importan los cargados por ti o los que tienen movimiento (los vacíos estimados son ruido)
    cerrados = [f for f in filas if f.clase == "cerrado" and (f.periodo.id or f.estimacion.total or f.pagado)][-3:]
    en_curso = next((f for f in filas if f.clase == "en_curso"), None)
    proximo = next((f for f in filas if f.clase == "proximo"), None)
    visibles = cerrados + [f for f in (en_curso, proximo) if f]

    por_pagar = sum(f.pendiente for f in cerrados)
    acumulado = (en_curso.estimacion.cargos + en_curso.estimacion.avances) if en_curso else 0
    con_saldo = sorted((f for f in cerrados if f.pendiente > 0), key=lambda f: f.periodo.pagar_hasta)
    reales = periodos_reales(tarjeta.id)

    # proyección de cuotas de los próximos 12 meses (solo compras en cuotas y avances)
    por_mes: dict[str, dict] = {}
    for compra, cargos in con_cargos:
        for c in cargos:
            if c.de > 1 or compra.tipo == "avance":
                if c.periodo.hasta >= hoy:
                    fila = por_mes.setdefault(c.periodo.mes, {"mes": c.periodo.mes, "total": 0, "estimado": False, "items": []})
                    fila["total"] += c.monto
                    fila["estimado"] = fila["estimado"] or c.periodo.estimado
                    fila["items"].append((compra.descripcion, c.n, c.de, c.monto))
    proyeccion = sorted(por_mes.values(), key=lambda f: f["mes"])[:12]

    compras = sorted(tarjeta.compras, key=lambda c: (c.fecha, c.id), reverse=True)[:30]
    costos = [e for e in sorted(estados.values(), key=lambda e: e.fecha_cierre, reverse=True) if (e.intereses or e.comisiones)]
    return ResumenTarjeta(
        tarjeta=tarjeta, filas=visibles, por_pagar_cerrados=por_pagar, acumulado_en_curso=acumulado,
        total_sin_intereses=por_pagar + acumulado, proximo_pago=con_saldo[0] if con_saldo else None,
        cupo=resumen_cupo(tarjeta, hoy), sin_periodos=not reales,
        falta_proximo=not any(p.desde > hoy for p in reales), proyeccion=proyeccion, compras=compras, costos=costos)


# --- pagos ------------------------------------------------------------------------------------

@dataclass
class ResultadoPago:
    movimiento: Movimiento
    pendiente: int          # lo que queda por pagar del estado
    interes_aprox: int      # interés aproximado si ese saldo pasa al rotativo
    es_menos_que_facturado: bool


def registrar_pago(tarjeta: TarjetaCredito, cuenta: Cuenta, monto: int, fecha: date,
                   estado: EstadoCuentaTarjeta | None, hoy: date) -> ResultadoPago:
    """Pago de la tarjeta desde una cuenta. No es gasto: baja el saldo de la cuenta y la deuda."""
    if monto <= 0:
        raise ErrorNegocio("El monto debe ser mayor a 0.")
    mov = Movimiento(fecha=fecha, monto=monto, descripcion=f"Pago tarjeta {tarjeta.nombre}", tipo="pago_tarjeta",
                     cuenta_id=cuenta.id, tarjeta_id=tarjeta.id, estado_cuenta_id=estado.id if estado else None)
    db.session.add(mov)
    db.session.commit()
    pendiente = 0
    if estado is not None:
        fila = next((f for f in resumen_tarjeta(tarjeta, hoy).filas if f.periodo.id == estado.id), None)
        pendiente = fila.pendiente if fila else 0
    return ResultadoPago(mov, pendiente, calc.interes_rotativo_aproximado(pendiente, tarjeta.tasa_interes_mensual), pendiente > 0)


def pendiente_a_regularizar(tarjeta: TarjetaCredito, corte: date, hoy: date) -> int:
    """Cuánto de lo facturado hasta `corte` figura sin pagar en la app (por ejemplo, cuotas que pagaste antes de usarla)."""
    cargos, pagos, _ = cargos_y_pagos(tarjeta, hoy)
    return calc.pendiente_hasta(cargos, pagos, corte)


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

    Cargos = gastos con la tarjeta ya registrados (compra al contado, 1.ª cuota, intereses y comisiones del estado) el día
    en que ocurrieron + cuotas 2, 3... y cuotas de avances, el día del corte en que se facturan."""
    cargos: list[calc.Hecho] = [(m.fecha, m.id, m.monto)
                                for m in Movimiento.query.filter_by(tarjeta_id=tarjeta.id, tipo="gasto").all()]
    _, con_cargos = cargos_de_tarjeta(tarjeta, hoy - timedelta(days=40), calc.sumar_meses(hoy, 2))
    for compra, lista in con_cargos:
        for c in lista:
            if compra.tipo == "avance" or c.n >= 2:
                cargos.append((c.periodo.hasta, 0, c.monto))
    pagos: list[calc.Hecho] = [(m.fecha, m.id, m.monto)
                               for m in Movimiento.query.filter_by(tarjeta_id=tarjeta.id, tipo="pago_tarjeta").all()]
    return cargos, pagos, con_cargos


def tarjetas_del_mes(mes: str, hoy: date) -> TarjetasDelMes:
    resultado = TarjetasDelMes()
    costos_id = None
    for tarjeta in TarjetaCredito.query.filter_by(activa=True).all():
        cargos, pagos, con_cargos = cargos_y_pagos(tarjeta, hoy)
        # Un pago cubre lo que ya habías registrado (lo más antiguo primero); lo que sobra, por ejemplo la deuda que ya
        # tenías antes de usar la app, es plata nueva que sale y sí baja el disponible.
        a = calc.aplicar_pagos(cargos, pagos, mes)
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
                    if compra.categoria_id and c.capital:
                        resultado.por_categoria[compra.categoria_id] = resultado.por_categoria.get(compra.categoria_id, 0) + c.capital
                    if c.interes:
                        costos_id = costos_id or categoria_costos_financieros().id
                        resultado.por_categoria[costos_id] = resultado.por_categoria.get(costos_id, 0) + c.interes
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
