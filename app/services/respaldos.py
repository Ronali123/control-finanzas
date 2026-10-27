"""Respaldos de la base de datos SQLite: copias consistentes (API de respaldo de SQLite) en una carpeta.

Sin dependencias de Flask. Los automáticos (uno por día) se limitan a los más recientes; los manuales se conservan siempre.
"""
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

AUTOMATICOS_A_CONSERVAR = 14


@dataclass(frozen=True)
class Respaldo:
    nombre: str
    tamano: int
    fecha: datetime

    @property
    def automatico(self) -> bool:
        return "_auto_" in self.nombre


def crear(ruta_db: Path, carpeta: Path, ahora: datetime, tipo: str = "manual") -> Path:
    """Copia la base a `carpeta` y devuelve la ruta del respaldo."""
    if not Path(ruta_db).is_file():
        raise FileNotFoundError("La base de datos no existe todavía.")
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"finanzas_{tipo}_{ahora:%Y%m%d_%H%M%S}.db"
    origen = sqlite3.connect(str(ruta_db))
    copia = sqlite3.connect(str(destino))
    try:
        origen.backup(copia)
    finally:
        copia.close()
        origen.close()
    return destino


def listar(carpeta: Path) -> list[Respaldo]:
    """Respaldos de la carpeta, del más reciente al más antiguo."""
    if not carpeta.is_dir():
        return []
    filas = [Respaldo(p.name, p.stat().st_size, datetime.fromtimestamp(p.stat().st_mtime))
             for p in carpeta.glob("finanzas_*.db")]
    return sorted(filas, key=lambda r: r.nombre, reverse=True)


def respaldo_diario(ruta_db: Path, carpeta: Path, ahora: datetime) -> Path | None:
    """Crea el respaldo automático del día si aún no existe y borra los automáticos más viejos. None si ya había uno hoy."""
    if any(r.nombre.startswith(f"finanzas_auto_{ahora:%Y%m%d}") for r in listar(carpeta)):
        return None
    creado = crear(ruta_db, carpeta, ahora, "auto")
    automaticos = [r for r in listar(carpeta) if r.automatico]
    for viejo in automaticos[AUTOMATICOS_A_CONSERVAR:]:
        (carpeta / viejo.nombre).unlink(missing_ok=True)
    return creado


def ruta_de(carpeta: Path, nombre: str) -> Path | None:
    """Ruta de un respaldo por su nombre, o None si no es uno de la carpeta (evita salirse de ella)."""
    if "/" in nombre or "\\" in nombre or not nombre.startswith("finanzas_") or not nombre.endswith(".db"):
        return None
    ruta = carpeta / nombre
    return ruta if ruta.is_file() else None
