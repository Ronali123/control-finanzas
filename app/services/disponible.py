"""Cálculo del disponible real del mes y del disponible por día.

Funciones puras: reciben enteros (CLP) y fechas, devuelven enteros. Sin Flask ni base de datos.

Disponible real del mes =
    ingresos del mes (recibidos + esperados)
    - gastado hasta hoy
    - comprometido pendiente
    - ahorro planificado del mes
    - lo enviado desde la cuenta principal a otras cuentas (neto de lo que vuelve), aparte del ahorro del mes
Disponible por día = disponible real / días que faltan para el próximo ingreso.
Además se informa el «disponible con lo ya recibido»: lo mismo sin contar los ingresos esperados.
"""
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class EntradaDisponible:
    ingresos_recibidos: int
    ingresos_esperados: int
    gastado_hasta_hoy: int
    comprometido_pendiente: int
    ahorro_planificado: int
    hoy: date
    proximo_ingreso: date
    enviado_a_otras_cuentas: int = 0   # neto: lo que sale de la principal hacia otras cuentas menos lo que vuelve


@dataclass(frozen=True)
class ResultadoDisponible:
    ingresos_total: int
    disponible_real: int
    dias_restantes: int
    disponible_por_dia: int
    # versión prudente: sin contar los ingresos que aún no recibes
    disponible_recibido: int = 0
    disponible_recibido_por_dia: int = 0


def dias_hasta_proximo_ingreso(hoy: date, proximo_ingreso: date) -> int:
    """Días que quedan contando hoy y hasta el día anterior al próximo ingreso. Mínimo 1."""
    return max(1, (proximo_ingreso - hoy).days)


def dividir_hacia_cero(numerador: int, divisor: int) -> int:
    """División entera que trunca hacia cero (así un disponible negativo no se 'infla' hacia abajo)."""
    if numerador >= 0:
        return numerador // divisor
    return -((-numerador) // divisor)


def calcular_disponible(e: EntradaDisponible) -> ResultadoDisponible:
    ingresos_total = e.ingresos_recibidos + e.ingresos_esperados
    disponible_real = (
        ingresos_total - e.gastado_hasta_hoy - e.comprometido_pendiente - e.ahorro_planificado
        - e.enviado_a_otras_cuentas
    )
    disponible_recibido = disponible_real - e.ingresos_esperados
    dias = dias_hasta_proximo_ingreso(e.hoy, e.proximo_ingreso)
    return ResultadoDisponible(
        ingresos_total=ingresos_total,
        disponible_real=disponible_real,
        dias_restantes=dias,
        disponible_por_dia=dividir_hacia_cero(disponible_real, dias),
        disponible_recibido=disponible_recibido,
        disponible_recibido_por_dia=dividir_hacia_cero(disponible_recibido, dias),
    )
