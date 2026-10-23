"""Cálculos de tarjetas de crédito. Funciones puras (sin Flask ni base de datos), todo en enteros.

Ideas centrales:
- Los periodos salen SOLO del día de cierre de la tarjeta: cada mes cierra ese día (o el último del mes si es más corto) y
  empieza el día siguiente al cierre anterior. No hay intereses ni estados de cuenta: la app sirve para avisar cuánto pagar
  antes del cierre y que lo comprado no se facture.
- Una compra cae en el primer periodo cuyo corte (hasta) es igual o posterior a su fecha. En cuotas, la cuota 1 va a
  ese periodo y las siguientes a los periodos que vienen.
"""
from dataclasses import dataclass
from datetime import date, timedelta

from .fechas import fecha_en_mes, mes_siguiente


@dataclass(frozen=True)
class Periodo:
    desde: date
    hasta: date          # cierre

    @property
    def mes(self) -> str:
        """Mes del cierre, 'YYYY-MM' (es el «mes en que se factura»)."""
        return f"{self.hasta.year:04d}-{self.hasta.month:02d}"


@dataclass(frozen=True)
class Cargo:
    """Una cuota (o el total, si fue al contado) que se factura en un periodo."""
    n: int                 # número de cuota (1 si es contado)
    de: int                # total de cuotas
    monto: int             # lo que se cobra en este periodo
    periodo: Periodo


# --- fechas -----------------------------------------------------------------------------------

def sumar_meses(f: date, n: int) -> date:
    """Mismo día n meses después (o antes si n < 0); si el mes es más corto usa su último día."""
    indice = f.year * 12 + (f.month - 1) + n
    año, mes = divmod(indice, 12)
    return fecha_en_mes(año, mes + 1, f.day)


def _cierre(año: int, mes: int, dia_cierre: int) -> date:
    return fecha_en_mes(año, mes, dia_cierre)


def periodos_por_cierre(dia_cierre: int, fecha_min: date, fecha_max: date) -> list[Periodo]:
    """Periodos mensuales que cubren [fecha_min, fecha_max] según el día de cierre. Sin día de cierre: lista vacía."""
    if not dia_cierre:
        return []
    indice = fecha_min.year * 12 + fecha_min.month - 1 - 1          # un mes antes, para cubrir la fecha mínima
    periodos = []
    while True:
        año, mes0 = divmod(indice, 12)
        año_ant, mes_ant0 = divmod(indice - 1, 12)
        hasta = _cierre(año, mes0 + 1, dia_cierre)
        desde = _cierre(año_ant, mes_ant0 + 1, dia_cierre) + timedelta(days=1)
        if hasta >= fecha_min:
            periodos.append(Periodo(desde, hasta))
        if hasta >= fecha_max and periodos:
            return periodos
        indice += 1


def indice_de_periodo(periodos: list[Periodo], fecha: date) -> int | None:
    """Posición del primer periodo cuyo corte es igual o posterior a `fecha` (None si no hay)."""
    for i, p in enumerate(periodos):
        if p.hasta >= fecha:
            return i
    return None


# --- compras y cuotas -------------------------------------------------------------------------

def asignar_cargos(fecha: date, monto_total: int, num_cuotas: int, valor_cuota: int, periodos: list[Periodo]) -> list[Cargo]:
    """Reparte una compra en cargos por periodo. Los periodos deben cubrir la fecha y las cuotas
    (usar `periodos_por_cierre`). Contado: un cargo por el total."""
    i = indice_de_periodo(periodos, fecha)
    if i is None or i + max(1, num_cuotas) > len(periodos):
        return []
    if num_cuotas <= 1:
        return [Cargo(n=1, de=1, monto=monto_total, periodo=periodos[i])]
    return [Cargo(n=k, de=num_cuotas, monto=valor_cuota, periodo=periodos[i + k - 1]) for k in range(1, num_cuotas + 1)]


def cupo_utilizado_estimado(inicial: int, compras_totales: int, avances_totales: int, pagos: int) -> int:
    """Aproximación del cupo usado: lo que ya debías + lo comprado (precio) + avances - lo pagado."""
    return max(0, inicial + compras_totales + avances_totales - pagos)


def dias_para(fecha: date, hoy: date) -> int:
    """Días desde hoy hasta `fecha` (negativo si ya pasó)."""
    return (fecha - hoy).days


# --- cómo se aplican los pagos a la deuda de la tarjeta (para el disponible del mes) -------------

# Un hecho con fecha: (fecha, orden dentro del mismo día, monto). El orden desempata el mismo día (p. ej. el id del
# movimiento): un pago hecho ANTES de una compra no puede cubrirla, aunque sea el mismo día.
Hecho = tuple[date, int, int]


@dataclass(frozen=True)
class AplicacionPagos:
    """Qué pasó en un mes con lo comprado con tarjeta y con los pagos de la tarjeta."""
    cargos: int          # lo comprado/facturado con tarjeta en el mes (ya descontado del disponible como «por pagar»)
    pagado_del_mes: int  # pagos hechos este mes que cubrieron cargos de este mes: pasan de «por pagar» a «gastado»
    liberado: int        # pagos hechos este mes que cubrieron compras de meses anteriores (ya se descontaron entonces)
    exceso: int          # pagos de este mes que no cubren nada registrado (p. ej. deuda anterior a la app)
    por_pagar: int       # cargos de este mes que siguen sin pagar

    @property
    def gastado(self) -> int:
        """Dinero que salió de tus cuentas y sí pesa en este mes."""
        return self.pagado_del_mes + self.exceso


def _mes_de(f: date) -> str:
    return f"{f.year:04d}-{f.month:02d}"


def aplicar_pagos(cargos: list[Hecho], pagos: list[Hecho], mes_objetivo: str) -> AplicacionPagos:
    """Aplica los pagos de la tarjeta, en el orden en que ocurrieron, a lo más antiguo primero.

    Cada pago solo cubre cargos que ya existían cuando se hizo (misma fecha y orden anterior). Lo que no cubre nada
    registrado es «exceso»: plata nueva que sale (por ejemplo, pagar una deuda que ya tenías antes de usar la app).
    Así un pago nunca se cuenta dos veces: lo de meses anteriores ya se descontó cuando se compró.
    """
    pendientes = [[f, o, m] for f, o, m in sorted(cargos)]
    pagado_mes = liberado = exceso = 0
    for fecha, orden, monto in sorted(pagos):
        resto = monto
        for c in pendientes:
            if resto == 0:
                break
            if c[2] == 0 or (c[0], c[1]) > (fecha, orden):
                continue                      # ya pagado, o todavía no existía cuando se pagó
            usado = min(resto, c[2])
            c[2] -= usado
            resto -= usado
            if _mes_de(fecha) == mes_objetivo:
                if _mes_de(c[0]) == mes_objetivo:
                    pagado_mes += usado
                elif _mes_de(c[0]) < mes_objetivo:
                    liberado += usado
        if resto and _mes_de(fecha) == mes_objetivo:
            exceso += resto
    del_mes = [c for c in pendientes if _mes_de(c[0]) == mes_objetivo]
    cargos_mes = sum(m for f, o, m in cargos if _mes_de(f) == mes_objetivo)
    return AplicacionPagos(cargos_mes, pagado_mes, liberado, exceso, sum(c[2] for c in del_mes))


def pendiente_hasta(cargos: list[Hecho], pagos: list[Hecho], corte: date) -> int:
    """Lo que sigue sin pagar de los cargos con fecha hasta `corte` (inclusive), después de aplicar todos los pagos
    con la misma regla que `aplicar_pagos`: cada pago cubre cargos ya existentes, lo más antiguo primero."""
    pendientes = [[f, o, m] for f, o, m in sorted(cargos)]
    for fecha, orden, monto in sorted(pagos):
        resto = monto
        for c in pendientes:
            if resto == 0:
                break
            if c[2] == 0 or (c[0], c[1]) > (fecha, orden):
                continue
            usado = min(resto, c[2])
            c[2] -= usado
            resto -= usado
    return sum(c[2] for c in pendientes if c[0] <= corte)


def pendiente_por_periodo(cargos: list[tuple[date, int, int, date]], pagos: list[Hecho]) -> dict[date, int]:
    """Lo que sigue sin pagar de cada periodo (clave: su cierre), tras aplicar los pagos en el orden en que ocurrieron.

    `cargos` son (fecha, orden, monto, cierre_del_periodo). Misma regla que `aplicar_pagos`: cada pago cubre solo cargos que
    ya existían cuando se hizo, lo más antiguo primero."""
    pendientes = [[f, o, m, h] for f, o, m, h in sorted(cargos)]
    for fecha, orden, monto in sorted(pagos):
        resto = monto
        for c in pendientes:
            if resto == 0:
                break
            if c[2] == 0 or (c[0], c[1]) > (fecha, orden):
                continue
            usado = min(resto, c[2])
            c[2] -= usado
            resto -= usado
    por_periodo: dict[date, int] = {}
    for _, _, monto, hasta in pendientes:
        por_periodo[hasta] = por_periodo.get(hasta, 0) + monto
    return por_periodo
