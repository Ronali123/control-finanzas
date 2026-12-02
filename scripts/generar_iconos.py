"""Genera los íconos de la app (PNG) desde app/static/img/icono.svg.

Uso:  python scripts/generar_iconos.py
Requiere Playwright con Chrome instalado (channel='chrome'). Escribe en app/static/img/:
  icono-192.png, icono-512.png, icono-maskable-512.png y apple-touch-icon.png.
El SVG fuente debe tener un <rect id="fondo" ...> (el fondo con esquinas redondeadas) y un <g id="glifo"> (el dibujo).
La versión «maskable» usa el fondo a sangre y reduce el dibujo al 78 % para respetar la zona segura del 80 %.
"""
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

IMG = Path(__file__).resolve().parent.parent / "app" / "static" / "img"


def variante_maskable(svg: str) -> str:
    """Fondo a sangre (sin esquinas redondeadas) y dibujo reducido al centro."""
    svg = re.sub(r'(<rect id="fondo"[^>]*?)\s+rx="\d+"', r"\1", svg)
    return svg.replace('<g id="glifo">', '<g id="glifo" transform="translate(256 256) scale(.78) translate(-256 -256)">')


def renderizar(pagina, svg: str, lado: int, destino: Path, transparente: bool) -> None:
    svg = re.sub(r'width="512" height="512"', f'width="{lado}" height="{lado}"', svg, count=1)
    pagina.set_viewport_size({"width": lado, "height": lado})
    pagina.set_content(f'<html><body style="margin:0;background:transparent">{svg}</body></html>')
    pagina.screenshot(path=str(destino), omit_background=transparente, clip={"x": 0, "y": 0, "width": lado, "height": lado})
    print("listo:", destino.relative_to(IMG.parent.parent.parent))


def main() -> int:
    fuente = IMG / "icono.svg"
    if not fuente.exists():
        print("Falta", fuente)
        return 1
    svg = fuente.read_text(encoding="utf-8")
    svg = re.sub(r"<\?xml[^>]*\?>", "", svg)
    maskable = variante_maskable(svg)
    with sync_playwright() as p:
        navegador = p.chromium.launch(channel="chrome")
        pagina = navegador.new_page()
        renderizar(pagina, svg, 192, IMG / "icono-192.png", True)
        renderizar(pagina, svg, 512, IMG / "icono-512.png", True)
        renderizar(pagina, maskable, 512, IMG / "icono-maskable-512.png", False)
        renderizar(pagina, maskable, 180, IMG / "apple-touch-icon.png", False)  # iOS redondea solo las esquinas
        navegador.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
