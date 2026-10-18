"""Cálculos de tarjetas de crédito. Funciones puras (sin Flask ni base de datos), todo en enteros.

Ideas centrales:
- Los periodos de facturación VARÍAN: no hay un día de cierre fijo. Cada periodo trae sus fechas (desde, hasta y
  pagar hasta). Si falta alguno, se estima a partir del vecino y se marca `estimado=True`: nunca se presenta como dato real.
- Una compra cae en el primer periodo cuyo corte (hasta) es igual o posterior a su fecha. En cuotas, la cuota 1 va a
  ese periodo y las siguientes a los periodos que vienen.
- NO se replica el cálculo del banco: se estima el facturado sumando lo registrado, y el usuario lo compara con el real.
"""
from dataclasses import dataclass
from datetime import date, timedelta

from .fechas import fecha_en_mes, mes_siguiente, ultimo_dia_mes


@dataclass(frozen=True)
class Periodo:
    desde: date
    hasta: date          # corte
    pagar_hasta: date    # vencimiento
    estimado: bool = False
    id: int | None = None

    @property
    def mes(self) -> str:
        """Mes del corte, 'YYYY-MM' (es el «mes en que se factura»)."""
        return f"{self.hasta.year:04d}-{self.hasta.month:02d}"


@dataclass(frozen=True)
class Cargo:
    """Una cuota (o el total, si fue al contado) que se factura en un periodo."""
    n: int                 # número de cuota (1 si es contado)
    de: int                # total de cuotas
    monto: int             # lo que se cobra en este periodo
    interes: int           # parte de `monto` que es interés (queda en 'Costos financieros')
    periodo: Periodo

    @property
    def capital(self) -> int:
        return self.monto - self.interes


@dataclass(frozen=True)
class Estimacion:
    """Desglose del monto facturado estimado de un periodo."""
    cargos: int                 # compras al contado y cuotas que se facturan en el periodo
    avances: int                # cuotas de avances en efectivo
    saldo_arrastrado: int       # lo que quedó sin pagar del estado anterior (pasa al rotativo)
    interes_rotativo: int       # interés aproximado sobre ese saldo
    total: int


# --- fechas -----------------------------------------------------------------------------------

def sumar_meses(f: date, n: int) -> date:
    """Mismo día n meses después (o antes si n < 0); si el mes es más corto usa su último día."""
    indice = f.year * 12 + (f.month - 1) + n
    año, mes = divmod(indice, 12)
    return fecha_en_mes(año, mes + 1, f.day)


def desplazar_periodo(base: Periodo, n: int) -> Periodo:
    """Estima el periodo que está n meses después de `base` (n negativo: antes). Marca estimado=True."""
    hasta = sumar_meses(base.hasta, n)
    desde = sumar_meses(base.hasta, n - 1) + timedelta(days=1)
    return Periodo(desde=desde, hasta=hasta, pagar_hasta=sumar_meses(base.pagar_hasta, n), estimado=True)


def periodo_desde_dias(referencia: date, dia_cierre: int, dia_vencimiento: int | None) -> Periodo:
    """Periodo (estimado) que contiene `referencia`, a partir de los días de cierre y vencimiento de la ficha."""
    corte = fecha_en_mes(referencia.year, referencia.month, dia_cierre)
    if referencia > corte:
        corte = fecha_en_mes(*mes_siguiente(referencia.year, referencia.month), dia_cierre)
    anterior = sumar_meses(corte, -1)
    if dia_vencimiento:
        mismo_mes = fecha_en_mes(corte.year, corte.month, dia_vencimiento)
        pagar = mismo_mes if dia_vencimiento > dia_cierre else fecha_en_mes(*mes_siguiente(corte.year, corte.month), dia_vencimiento)
    else:
        pagar = corte + timedelta(days=15)
    return Periodo(desde=anterior + timedelta(days=1), hasta=corte, pagar_hasta=pagar, estimado=True)


def extender_periodos(periodos: list[Periodo], fecha_min: date, fecha_max: date,
                      dia_cierre: int | None = None, dia_vencimiento: int | None = None) -> list[Periodo]:
    """Devuelve los periodos ordenados, completando con estimados hasta cubrir [fecha_min, fecha_max].

    Sin periodos cargados y sin día de cierre no hay de dónde estimar: devuelve lista vacía."""
    lista = sorted(periodos, key=lambda p: p.hasta)
    if not lista:
        if not dia_cierre:
            return []
        lista = [periodo_desde_dias(fecha_min, dia_cierre, dia_vencimiento)]
    while lista[-1].hasta < fecha_max:
        lista.append(desplazar_periodo(lista[-1], 1))
    while lista[0].desde > fecha_min:
        lista.insert(0, desplazar_periodo(lista[0], -1))
    return lista


def indice_de_periodo(periodos: list[Periodo], fecha: date) -> int | None:
    """Posición del primer periodo cuyo corte es igual o posterior a `fecha` (None si no hay)."""
    for i, p in enumerate(periodos):
        if p.hasta >= fecha:
            return i
    return None


# --- compras y cuotas -------------------------------------------------------------------------

def interes_total_de_compra(monto_total: int, num_cuotas: int, valor_cuota: int, con_interes: bool) -> int:
    """Interés implícito: lo que se paga de más (cuotas x valor cuota - precio). 0 si no tiene interés."""
    if not con_interes or num_cuotas <= 1:
        return 0
    return max(0, valor_cuota * num_cuotas - monto_total)


def asignar_cargos(fecha: date, monto_total: int, num_cuotas: int, valor_cuota: int, con_interes: bool,
                   periodos: list[Periodo]) -> list[Cargo]:
    """Reparte una compra en cargos por periodo. Los periodos deben cubrir la fecha y las cuotas
    (usar `extender_periodos`). Contado: un cargo por el total."""
    i = indice_de_periodo(periodos, fecha)
    if i is None or i + max(1, num_cuotas) > len(periodos):
        return []
    if num_cuotas <= 1:
        return [Cargo(n=1, de=1, monto=monto_total, interes=0, periodo=periodos[i])]
    interes_total = interes_total_de_compra(monto_total, num_cuotas, valor_cuota, con_interes)
    por_cuota = interes_total // num_cuotas
    cargos = []
    for k in range(1, num_cuotas + 1):
        interes = por_cuota if k < num_cuotas else interes_total - por_cuota * (num_cuotas - 1)
        cargos.append(Cargo(n=k, de=num_cuotas, monto=valor_cuota, interes=interes, periodo=periodos[i + k - 1]))
    return cargos


# --- estimación del estado de cuenta ----------------------------------------------------------

def saldo_arrastrado(facturado_anterior: int, pagado_anterior: int) -> int:
    """Lo que quedó sin pagar del estado anterior. Nunca negativo."""
    return max(0, facturado_anterior - pagado_anterior)


def interes_rotativo_aproximado(saldo: int, tasa_mensual_centesimas: int | None) -> int:
    """Saldo x tasa mensual (en centésimas de %: 2,10 % -> 210). Es una estimación, no el cálculo del banco."""
    if not tasa_mensual_centesimas or saldo <= 0:
        return 0
    return saldo * tasa_mensual_centesimas // 10_000


def estimar_facturado(cargos_compras: int, cargos_avances: int, saldo_previo: int,
                      tasa_rotativo_centesimas: int | None) -> Estimacion:
    interes = interes_rotativo_aproximado(saldo_previo, tasa_rotativo_centesimas)
    return Estimacion(cargos=cargos_compras, avances=cargos_avances, saldo_arrastrado=saldo_previo,
                      interes_rotativo=interes, total=cargos_compras + cargos_avances + saldo_previo + interes)


def cupo_utilizado_estimado(inicial: int, compras_totales: int, avances_totales: int, pagos: int) -> int:
    """Aproximación del cupo usado: lo que ya debías + lo comprado (precio) + avances - lo pagado."""
    return max(0, inicial + compras_totales + avances_totales - pagos)


def dias_para(fecha: date, hoy: date) -> int:
    """Días desde hoy hasta `fecha` (negativo si ya pasó)."""
    return (fecha - hoy).days


# --- cómo se aplican los pagos a la deuda de la tarjeta (para el disponible del mes) -------------

@dataclass(frozen=True)
class AplicacionPagos:
    """Qué pasó en un mes con los pagos de la tarjeta, aplicados al más antiguo primero (FIFO)."""
    cargos: int              # lo comprado/facturado con tarjeta en el mes (ya descontado del disponible como «por pagar»)
    pagado_deuda_previa: int  # pagos a la deuda que ya existía al empezar a usar la app (no estaba descontada en ningún mes)
    liberado: int            # pagos de cargos de meses anteriores: ya se descontaron entonces, no afectan este mes
    pagado_del_mes: int      # pagos de cargos de este mismo mes: pasan de «por pagar» a «gastado»
    exceso: int              # pagos que no corresponden a ninguna deuda registrada (p. ej. intereses no anotados)
    por_pagar: int           # cargos de este mes que siguen sin pagar

    @property
    def gastado(self) -> int:
        """Dinero que salió de tus cuentas y sí pesa en este mes."""
        return self.pagado_deuda_previa + self.pagado_del_mes + self.exceso


def aplicar_pagos_fifo(deuda_inicial: int, meses: list[tuple[str, int, int]], mes_objetivo: str) -> AplicacionPagos:
    """Aplica los pagos de la tarjeta, mes a mes, primero a la deuda más antigua.

    `meses` es una lista de (mes 'YYYY-MM', cargos del mes, pagos del mes). El orden de aplicación es:
    1) la deuda previa a la app, 2) lo que quedó sin pagar de meses anteriores, 3) los cargos del propio mes.
    Así un pago nunca se cuenta dos veces: lo de meses anteriores ya se descontó cuando se compró.
    """
    por_mes: dict[str, list[int]] = {}
    for mes, cargos, pagos in meses:
        acumulado = por_mes.setdefault(mes, [0, 0])
        acumulado[0] += cargos
        acumulado[1] += pagos
    previa, anterior = max(0, deuda_inicial), 0
    for mes in sorted(m for m in set(por_mes) | {mes_objetivo} if m <= mes_objetivo):
        cargos, pagos = por_mes.get(mes, (0, 0))
        resto = pagos
        a_previa = min(resto, previa)
        previa, resto = previa - a_previa, resto - a_previa
        a_anterior = min(resto, anterior)
        anterior, resto = anterior - a_anterior, resto - a_anterior
        a_mes = min(resto, cargos)
        resto -= a_mes
        sin_pagar = cargos - a_mes
        if mes == mes_objetivo:
            return AplicacionPagos(cargos, a_previa, a_anterior, a_mes, resto, sin_pagar)
        anterior += sin_pagar
    raise AssertionError("el mes objetivo siempre está en la lista")
