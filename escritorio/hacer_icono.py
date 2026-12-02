"""Genera escritorio/finanzas.ico (16, 24, 32, 48, 64, 128 y 256 px) desde app/static/img/icono-512.png,
que a su vez sale de app/static/img/icono.svg con scripts/generar_iconos.py. Requiere Pillow."""
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
origen = RAIZ / "app" / "static" / "img" / "icono-512.png"
if not origen.exists():
    raise SystemExit(f"Falta {origen}: ejecuta primero  python scripts/generar_iconos.py")
imagen = Image.open(origen).convert("RGBA")
destino = Path(__file__).resolve().parent / "finanzas.ico"
imagen.save(destino, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("listo:", destino)
