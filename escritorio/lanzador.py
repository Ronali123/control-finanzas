"""Control de Finanzas para Windows: una ventana de escritorio (pywebview / WebView2) que abre la app publicada.

- Dirección: variable FINANZAS_URL, o «url» en escritorio.json junto al ejecutable, o la de producción.
- Una sola instancia por carpeta de instalación (si ya está abierta, la trae al frente).
- Perfil persistente en %LOCALAPPDATA%\ControlFinanzas (FINANZAS_DATA lo cambia): la sesión de 90 días sobrevive entre aperturas.
- Sin conexión: página local con botón «Reintentar». Los enlaces a otros sitios se abren en el navegador.
"""
import ctypes
import hashlib
import json
import os
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

TITULO = "Control de Finanzas"
URL_POR_DEFECTO = "https://control-finanzas-dc.vercel.app"
MINIMO = (360, 600)
TAMANO_INICIAL = (1280, 860)


def carpeta_exe() -> Path:
    """Carpeta del ejecutable (o de este archivo en desarrollo)."""
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


def carpeta_datos() -> Path:
    base = os.environ.get("FINANZAS_DATA") or str(Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ControlFinanzas")
    ruta = Path(base)
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def direccion() -> str:
    url = os.environ.get("FINANZAS_URL", "").strip()
    if not url:
        config = carpeta_exe() / "escritorio.json"
        if config.exists():
            try:
                url = str(json.loads(config.read_text(encoding="utf-8-sig")).get("url", "")).strip()
            except (OSError, ValueError):
                url = ""
    return (url or URL_POR_DEFECTO).rstrip("/") + "/"


def registrar(mensaje: str) -> None:
    """Sin consola no se ven los errores: quedan en un archivo de registro."""
    try:
        with open(carpeta_datos() / "escritorio.log", "a", encoding="utf-8") as f:
            f.write(mensaje + "\n")
    except OSError:
        pass


def tomar_instancia() -> bool:
    """Mutex con nombre ligado a la carpeta de instalación: otra copia (p. ej. la de prueba) no choca con la real."""
    huella = hashlib.sha1(str(carpeta_exe()).lower().encode("utf-8")).hexdigest()[:12]
    ctypes.windll.kernel32.CreateMutexW(None, False, f"Local\ControlFinanzas-{huella}")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def traer_al_frente() -> None:
    hwnd = ctypes.windll.user32.FindWindowW(None, TITULO)
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        ctypes.windll.user32.SetForegroundWindow(hwnd)


def respondio(url: str) -> bool:
    try:
        urllib.request.urlopen(url, timeout=6).close()
        return True
    except urllib.error.HTTPError:
        return True        # el servidor contestó (aunque sea con un error): hay conexión
    except Exception:  # noqa: BLE001
        return False


PAGINA_SIN_CONEXION = """<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Sin conexión</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;font:16px/1.5 'Segoe UI',system-ui,sans-serif;background:Canvas;color:CanvasText}
main{max-width:26rem;padding:1.5rem;text-align:center}h1{font-size:1.5rem;margin:0 0 .5rem}p{opacity:.8;margin:0 0 1.2rem}
button{font:inherit;font-weight:700;min-height:48px;padding:0 1.6rem;border:0;border-radius:10px;background:AccentColor;color:AccentColorText;cursor:pointer}</style></head>
<body><main><h1>Sin conexión</h1><p>No se pudo conectar con Control de Finanzas (__URL__). Revisa tu internet y vuelve a intentarlo.</p>
<button type="button" onclick="pywebview.api.reintentar()">Reintentar</button><p id="m" style="margin-top:1rem"></p></main></body></html>"""

# Se inyecta en cada página cargada: los enlaces a otros sitios y window.open salen al navegador del sistema.
JS_EXTERNOS = """(function(){if(window.__finanzasExternos)return;window.__finanzasExternos=true;
function ext(u){try{return new URL(u,location.href).origin!==location.origin}catch(e){return false}}
document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href]');if(a&&(ext(a.href)||a.target==='_blank')&&/^https?:/i.test(a.href)){e.preventDefault();pywebview.api.abrir_externo(a.href)}},true);
var wo=window.open;window.open=function(u){if(u&&/^https?:/i.test(u)){pywebview.api.abrir_externo(new URL(u,location.href).href);return null}return wo.apply(window,arguments)}})();"""


class Api:
    def __init__(self, url: str):
        self.url = url
        self.ventana = None

    def reintentar(self):
        if respondio(self.url):
            self.ventana.load_url(self.url)
        else:
            self.ventana.evaluate_js("document.getElementById('m').textContent='Todavía sin conexión.'")

    def abrir_externo(self, enlace: str):
        if urlparse(enlace).scheme in ("http", "https"):
            webbrowser.open(enlace)


def leer_tamano() -> tuple[int, int]:
    try:
        d = json.loads((carpeta_datos() / "ventana.json").read_text(encoding="utf-8"))
        return max(MINIMO[0], int(d["ancho"])), max(MINIMO[1], int(d["alto"]))
    except (OSError, ValueError, KeyError, TypeError):
        return TAMANO_INICIAL


def main() -> int:
    if not tomar_instancia():
        traer_al_frente()
        return 0
    import webview  # se importa aquí: así la comprobación de instancia es instantánea

    url = direccion()
    api = Api(url)
    ancho, alto = leer_tamano()
    conectado = respondio(url)
    ventana = webview.create_window(TITULO, url if conectado else None, html=None if conectado else PAGINA_SIN_CONEXION.replace("__URL__", url),
                                    width=ancho, height=alto, min_size=MINIMO, js_api=api)
    api.ventana = ventana

    def al_cargar():
        if conectado or ventana.get_current_url() not in (None, "about:blank"):
            try:
                ventana.evaluate_js(JS_EXTERNOS)
            except Exception as error:  # noqa: BLE001
                registrar(f"JS externos: {error}")

    def al_cerrar():
        try:
            (carpeta_datos() / "ventana.json").write_text(json.dumps({"ancho": ventana.width, "alto": ventana.height}), encoding="utf-8")
        except OSError:
            pass

    ventana.events.loaded += al_cargar
    ventana.events.closing += al_cerrar
    registrar(f"abriendo {url} (conexión: {conectado})")
    webview.start(storage_path=str(carpeta_datos() / "perfil"), private_mode=False)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001
        registrar(f"error fatal: {error!r}")
        raise
