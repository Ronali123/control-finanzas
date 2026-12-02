"""Punto de entrada para Vercel: expone la aplicación Flask como `app` (WSGI)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import crear_app  # noqa: E402

app = crear_app()

# DIAGNÓSTICO TEMPORAL: si una página da 404, muestra la ruta que recibió el servidor (sin datos personales). Se quita después.
_wsgi = app.wsgi_app


def _diagnostico(environ, start_response):
    guardado = {}

    def respuesta(estado, cabeceras, exc_info=None):
        guardado["args"] = (estado, cabeceras, exc_info)
        return lambda dato: None

    cuerpo = _wsgi(environ, respuesta)
    estado, cabeceras, exc_info = guardado["args"]
    if estado.startswith("404"):
        info = (f"404 desde la app. PATH_INFO={environ.get('PATH_INFO')!r} SCRIPT_NAME={environ.get('SCRIPT_NAME')!r} "
                f"QUERY={environ.get('QUERY_STRING')!r} CABECERAS_X={sorted(k for k in environ if k.startswith('HTTP_X_'))}")
        start_response("404 Not Found", [("Content-Type", "text/plain; charset=utf-8")])
        return [info.encode("utf-8")]
    start_response(estado, cabeceras, exc_info)
    return cuerpo


app.wsgi_app = _diagnostico
