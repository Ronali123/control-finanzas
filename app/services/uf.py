"""Conversión de UF a pesos con enteros (nunca float).

Convenciones de almacenamiento:
- Cuotas en UF: entero en diezmilésimas de UF (12,5 UF -> 125000).
- Valor de la UF: entero en centésimas de peso ($39.123,45 -> 3912345).
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

DECIMALES_UF = 4
DECIMALES_VALOR_UF = 2


def texto_a_entero(texto: str, decimales: int) -> int:
    """'12,5' -> 125000 (decimales=4). Acepta coma o punto decimal; con coma decimal el punto es
    separador de miles ('39.123,45')."""
    limpio = (texto or "").strip().replace(" ", "").replace("$", "")
    if "," in limpio:
        limpio = limpio.replace(".", "").replace(",", ".")
    try:
        valor = Decimal(limpio)
    except InvalidOperation:
        raise ValueError("número inválido")
    if not valor.is_finite() or valor < 0:
        raise ValueError("debe ser un número no negativo")
    return int((valor * (10 ** decimales)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def uf_a_clp(cuota_uf: int, valor_uf: int) -> int:
    """cuota en diezmilésimas de UF x valor UF en centésimas -> pesos enteros (redondeo half-up)."""
    producto = cuota_uf * valor_uf  # = pesos x 10^6
    divisor = 10 ** (DECIMALES_UF + DECIMALES_VALOR_UF)
    return (producto + divisor // 2) // divisor


def entero_a_texto(valor: int, decimales: int) -> str:
    """125000 (4 dec.) -> '12,5'; 3912345 (2 dec.) -> '39.123,45'. Quita ceros finales inútiles."""
    entero, fraccion = divmod(valor, 10 ** decimales)
    frac = str(fraccion).zfill(decimales).rstrip("0")
    miles = f"{entero:,}".replace(",", ".")
    return f"{miles},{frac}" if frac else miles
