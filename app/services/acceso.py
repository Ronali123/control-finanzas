"""Acceso con contraseña única: verificación y bloqueo temporal tras varios intentos fallidos.

Es una sola persona, así que el bloqueo es global (no por IP): tras MAX_FALLOS intentos seguidos fallidos no se acepta ningún
ingreso durante BLOQUEO_MINUTOS, ni siquiera con la contraseña correcta. El estado se guarda en la tabla Configuracion
(en la nube no hay memoria compartida entre visitas).
"""
import hashlib
from datetime import datetime, timedelta

from werkzeug.security import check_password_hash

from ..db import db
from . import ajustes

MAX_FALLOS = 5
BLOQUEO_MINUTOS = 15
LARGO_MINIMO = 10
_FALLOS = "acceso_fallos"
_BLOQUEO = "acceso_bloqueo_hasta"   # ISO, hora de Chile


def huella(hash_contrasena: str) -> str:
    """Identifica la contraseña vigente: si la cambias, las sesiones abiertas con la anterior dejan de valer."""
    return hashlib.sha256(hash_contrasena.encode()).hexdigest()[:16]


def minutos_de_bloqueo(ahora: datetime) -> int:
    """Minutos que faltan para poder intentar de nuevo (0 si no hay bloqueo)."""
    texto = ajustes.obtener(_BLOQUEO)
    if not texto:
        return 0
    try:
        hasta = datetime.fromisoformat(texto)
    except ValueError:
        return 0
    restante = (hasta - ahora).total_seconds()
    return int(restante // 60) + 1 if restante > 0 else 0


def intentar(hash_contrasena: str, clave: str, ahora: datetime) -> str:
    """'ok', 'mal' o 'bloqueado'. Registra los fallos y los bloqueos."""
    if minutos_de_bloqueo(ahora):
        return "bloqueado"
    if hash_contrasena and check_password_hash(hash_contrasena, clave or ""):
        ajustes.guardar(_FALLOS, 0)
        ajustes.guardar(_BLOQUEO, "")
        db.session.commit()
        return "ok"
    fallos = int(ajustes.obtener(_FALLOS, "0") or 0) + 1
    if fallos >= MAX_FALLOS:
        ajustes.guardar(_BLOQUEO, (ahora + timedelta(minutes=BLOQUEO_MINUTOS)).isoformat())
        fallos = 0
    ajustes.guardar(_FALLOS, fallos)
    db.session.commit()
    return "mal"


def siguiente_seguro(destino: str | None) -> str:
    """Solo se vuelve a una página de esta misma aplicación (evita redirigir a otro sitio)."""
    if destino and destino.startswith("/") and not destino.startswith("//") and "\\" not in destino:
        return destino
    return "/"
