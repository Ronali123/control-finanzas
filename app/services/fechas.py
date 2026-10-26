"""Utilidades de fechas. Funciones puras, sin dependencias de Flask ni de la base."""
import calendar
from datetime import date, timedelta


def ultimo_dia_mes(año: int, mes: int) -> int:
    return calendar.monthrange(año, mes)[1]


def fecha_en_mes(año: int, mes: int, dia: int) -> date:
    """Fecha del día `dia` en ese mes; si el mes es más corto, usa su último día (30 en febrero -> 28/29)."""
    return date(año, mes, min(dia, ultimo_dia_mes(año, mes)))


def mes_clave(f: date) -> str:
    """'2026-10' para una fecha cualquiera de octubre de 2026."""
    return f"{f.year:04d}-{f.month:02d}"


def partir_mes(clave: str) -> tuple[int, int]:
    año, mes = clave.split("-")
    return int(año), int(mes)


def mes_siguiente(año: int, mes: int) -> tuple[int, int]:
    return (año + 1, 1) if mes == 12 else (año, mes + 1)


def mes_anterior(clave: str) -> str:
    año, mes = partir_mes(clave)
    return f"{año - 1:04d}-12" if mes == 1 else f"{año:04d}-{mes - 1:02d}"


def mes_despues(clave: str) -> str:
    año, mes = mes_siguiente(*partir_mes(clave))
    return f"{año:04d}-{mes:02d}"


def mes_sugerido_ingreso(f: date) -> str:
    """Mes al que suele pertenecer un sueldo recibido en `f`: desde el día 20 se paga el mes que viene."""
    return mes_despues(mes_clave(f)) if f.day >= 20 else mes_clave(f)


def rango_mes(clave: str) -> tuple[date, date]:
    """Primer y último día del mes."""
    año, mes = partir_mes(clave)
    return date(año, mes, 1), date(año, mes, ultimo_dia_mes(año, mes))


def ultimo_dia_habil(año: int, mes: int) -> date:
    """Último día del mes que no es sábado ni domingo (los feriados no se consideran)."""
    f = date(año, mes, ultimo_dia_mes(año, mes))
    while f.weekday() >= 5:
        f -= timedelta(days=1)
    return f


def proximo_ingreso(hoy: date, dias_ingreso: list) -> date:
    """Próxima fecha de ingreso ESTRICTAMENTE posterior a hoy. Cada ingreso es un día del mes (int) o una
    función (año, mes) -> fecha, p. ej. el último día hábil.

    Si hoy es el día de ingreso, ese ingreso ya cuenta como recibido/esperado de este mes y el
    próximo es el del mes siguiente. Sin ingresos configurados, se asume el primer día del mes siguiente.
    """
    año_sig, mes_sig = mes_siguiente(hoy.year, hoy.month)
    if not dias_ingreso:
        return date(año_sig, mes_sig, 1)
    candidatos = []
    for dia in dias_ingreso:
        en_mes = dia if callable(dia) else (lambda a, m, d=dia: fecha_en_mes(a, m, d))
        este_mes = en_mes(hoy.year, hoy.month)
        candidatos.append(este_mes if este_mes > hoy else en_mes(año_sig, mes_sig))
    return min(candidatos)
