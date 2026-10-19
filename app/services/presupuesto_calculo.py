"""Cálculos de estimación de gastos variables y de presupuesto. Funciones puras (sin Flask ni base de datos), en enteros."""

VENTANAS_PROMEDIO = (3, 6, 12)
VENTANA_POR_DEFECTO = 3

UMBRAL_AMARILLO = 70   # % del presupuesto desde el cual la barra pasa a amarillo
UMBRAL_ROJO = 90       # % sobre el cual pasa a rojo
MARGEN_SEMAFORO = 10   # puntos porcentuales de tolerancia sobre el avance del mes


def promedio_estimado(montos_recientes: list[int], ventana: int) -> int | None:
    """Promedio de los últimos `ventana` montos pagados (la lista viene del más reciente al más antiguo).

    Redondea al peso más cercano (mitades hacia arriba). None si no hay historial: ahí se usa el monto manual."""
    usados = montos_recientes[:ventana]
    if not usados:
        return None
    return (sum(usados) * 2 + len(usados)) // (2 * len(usados))


def porcentaje(gastado: int, presupuesto: int) -> int:
    """% gastado del presupuesto, truncado. Sin presupuesto: 0."""
    if presupuesto <= 0:
        return 0
    return gastado * 100 // presupuesto


def color_barra(pct: int) -> str:
    """verde < 70 %, amarillo de 70 a 90 %, rojo sobre 90 %."""
    if pct > UMBRAL_ROJO:
        return "rojo"
    if pct >= UMBRAL_AMARILLO:
        return "amarillo"
    return "verde"


def porcentaje_de_dias(dia: int, dias_del_mes: int) -> int:
    return dia * 100 // dias_del_mes


def semaforo_mes(pct_gastado: int, pct_dias: int) -> str:
    """Verde si el % gastado va por debajo (o igual) del % de días transcurridos, amarillo hasta +10 puntos, rojo sobre eso."""
    if pct_gastado <= pct_dias:
        return "verde"
    if pct_gastado <= pct_dias + MARGEN_SEMAFORO:
        return "amarillo"
    return "rojo"
