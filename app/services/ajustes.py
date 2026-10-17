"""Parámetros globales (tabla Configuracion): ahorro mensual planificado y valor de la UF."""
from ..db import db
from ..models import Configuracion

AHORRO_MENSUAL = "ahorro_mensual"
VALOR_UF = "valor_uf"            # centésimas de peso
VALOR_UF_FECHA = "valor_uf_fecha"  # ISO, informativo


def obtener(clave: str, defecto: str = "") -> str:
    fila = db.session.get(Configuracion, clave)
    return fila.valor if fila else defecto


def guardar(clave: str, valor) -> None:
    fila = db.session.get(Configuracion, clave)
    if fila is None:
        db.session.add(Configuracion(clave=clave, valor=str(valor)))
    else:
        fila.valor = str(valor)


def _entero(clave: str) -> int:
    try:
        return int(obtener(clave, "0") or 0)
    except ValueError:
        return 0


def ahorro_mensual() -> int:
    return _entero(AHORRO_MENSUAL)


def valor_uf() -> int:
    """Valor de la UF en centésimas de peso (0 = no definido)."""
    return _entero(VALOR_UF)
