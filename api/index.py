"""Punto de entrada para Vercel: expone la aplicación Flask como `app` (WSGI)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import crear_app  # noqa: E402

app = crear_app()
