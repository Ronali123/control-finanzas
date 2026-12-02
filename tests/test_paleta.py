"""La paleta vive SOLO en app/static/css/tokens.css: ningún otro CSS, JS propio ni plantilla escribe colores sueltos."""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent / "app"
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
FUNCIONES = re.compile(r"\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\s*\(", re.I)
NOMBRES = re.compile(
    r"(?:color|background(?:-color)?|border(?:-[a-z]+)*|fill|stroke|outline(?:-color)?|box-shadow|accent-color)\s*[:=]\s*"
    r"['\"]?[^;'\"}]*\b(?:red|green|blue|white|black|gray|grey|orange|yellow|purple|pink|brown|navy|teal|silver)\b", re.I)


def _archivos():
    css = [p for p in (RAIZ / "static" / "css").glob("*.css") if p.name != "tokens.css"]
    js = [p for p in (RAIZ / "static" / "js").glob("*.js") if p.name != "chart.umd.js"]  # chart.umd.js es de terceros
    return css + js + list((RAIZ / "templates").rglob("*.html"))


def _lineas(ruta: Path):
    texto = ruta.read_text(encoding="utf-8")
    if ruta.suffix == ".css":
        texto = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
    for n, linea in enumerate(texto.splitlines(), 1):
        # el valor inicial de un <input type="color"> es el color de una categoría (dato, no paleta de la interfaz)
        if 'type="color"' in linea:
            continue
        yield n, linea


def test_no_hay_colores_fuera_de_tokens_css():
    sueltos = []
    for ruta in _archivos():
        for n, linea in _lineas(ruta):
            if HEX.search(linea) or FUNCIONES.search(linea) or NOMBRES.search(linea):
                sueltos.append(f"{ruta.relative_to(RAIZ)}:{n}: {linea.strip()[:90]}")
    assert not sueltos, "Colores fuera de tokens.css:\n" + "\n".join(sueltos)


def test_tokens_css_define_la_paleta_pizarra_con_modo_claro_y_oscuro():
    tokens = (RAIZ / "static" / "css" / "tokens.css").read_text(encoding="utf-8")
    for nombre in ("--riel", "--riel-activo", "--riel-texto", "--marca", "--fondo", "--superficie", "--tinta", "--tinta-suave",
                   "--acento", "--acento-tinta", "--sobre-acento", "--ok", "--aviso", "--urgente", "--borde", "--borde-control"):
        assert re.search(rf"{re.escape(nombre)}:\s*light-dark\(", tokens), nombre
    assert 'data-tema="oscuro"' in tokens and 'data-tema="claro"' in tokens


def test_las_variables_usadas_existen_en_tokens_o_en_styles():
    tokens = (RAIZ / "static" / "css" / "tokens.css").read_text(encoding="utf-8")
    estilos = (RAIZ / "static" / "css" / "styles.css").read_text(encoding="utf-8")
    definidas = set(re.findall(r"(--[a-z0-9-]+)\s*:", tokens + estilos))
    usadas = set()
    for ruta in _archivos():
        usadas |= set(re.findall(r"var\((--[a-z0-9-]+)", ruta.read_text(encoding="utf-8")))
        usadas |= set(re.findall(r"colorDe\('(--[a-z0-9-]+)'\)", ruta.read_text(encoding="utf-8")))
    assert not (usadas - definidas), f"Variables sin definir: {sorted(usadas - definidas)}"
