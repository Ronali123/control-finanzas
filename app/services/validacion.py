"""Validación y conversión de datos de formularios. Cada función lanza ErrorValidacion con un mensaje claro."""
from datetime import date


class ErrorValidacion(Exception):
    pass


def requerido(texto, campo: str, largo_max: int = 120) -> str:
    valor = (texto or "").strip()
    if not valor:
        raise ErrorValidacion(f"{campo}: es obligatorio.")
    if len(valor) > largo_max:
        raise ErrorValidacion(f"{campo}: máximo {largo_max} caracteres.")
    return valor


def opcional(texto, campo: str, largo_max: int = 200) -> str | None:
    valor = (texto or "").strip()
    if len(valor) > largo_max:
        raise ErrorValidacion(f"{campo}: máximo {largo_max} caracteres.")
    return valor or None


def monto(texto, campo: str, minimo: int = 1) -> int:
    """Entero en CLP. Acepta '$1.234.567' o '1234567'. Con minimo=1 exige un monto positivo."""
    limpio = (str(texto) if texto is not None else "").strip().replace("$", "").replace(".", "").replace(" ", "")
    if not limpio:
        raise ErrorValidacion(f"{campo}: ingresa un monto.")
    if not limpio.isdigit():
        raise ErrorValidacion(f"{campo}: debe ser un número entero positivo, sin decimales.")
    valor = int(limpio)
    if valor < minimo:
        raise ErrorValidacion(f"{campo}: debe ser {'mayor a 0' if minimo >= 1 else 'cero o más'}.")
    return valor


def monto_opcional(texto, campo: str) -> int | None:
    if not (texto or "").strip():
        return None
    return monto(texto, campo, minimo=0)


def fecha(texto, campo: str = "Fecha") -> date:
    try:
        return date.fromisoformat((texto or "").strip())
    except ValueError:
        raise ErrorValidacion(f"{campo}: fecha inválida.")


def mes(texto, por_defecto: str, campo: str = "Mes que afecta") -> str:
    """'YYYY-MM'. Vacío = `por_defecto`."""
    valor = (texto or "").strip()
    if not valor:
        return por_defecto
    try:
        date.fromisoformat(valor + "-01")
    except ValueError:
        raise ErrorValidacion(f"{campo}: mes inválido.")
    return valor


def dia_del_mes(texto, campo: str = "Día") -> int:
    try:
        valor = int((texto or "").strip())
    except ValueError:
        raise ErrorValidacion(f"{campo}: ingresa un número entre 1 y 31.")
    if not 1 <= valor <= 31:
        raise ErrorValidacion(f"{campo}: debe estar entre 1 y 31.")
    return valor


def entero(texto, campo: str, minimo: int = 0, maximo: int = 10_000) -> int:
    try:
        valor = int((texto or "").strip())
    except ValueError:
        raise ErrorValidacion(f"{campo}: ingresa un número entero.")
    if not minimo <= valor <= maximo:
        raise ErrorValidacion(f"{campo}: debe estar entre {minimo} y {maximo}.")
    return valor


def una_de(texto, campo: str, opciones) -> str:
    valor = (texto or "").strip()
    if valor not in opciones:
        raise ErrorValidacion(f"{campo}: opción inválida.")
    return valor
