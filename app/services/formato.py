"""Formato de montos en CLP: sin decimales, con punto como separador de miles ($1.234.567)."""


def clp(valor: int | None) -> str:
    if valor is None:
        return "—"
    signo = "-" if valor < 0 else ""
    return f"{signo}${abs(int(valor)):,}".replace(",", ".")


def miles(valor: int | None) -> str:
    """1234567 -> '1.234.567' (sin signo de pesos)."""
    if valor is None:
        return ""
    return f"{int(valor):,}".replace(",", ".")
