"""Control de Finanzas para Windows: una ventana de escritorio (pywebview / WebView2) que abre la app publicada.

- Dirección: variable FINANZAS_URL, o «url» en escritorio.json junto al ejecutable, o la de producción.
- Una sola instancia por carpeta de instalación (si ya está abierta, la trae al frente).
- Perfil persistente en %LOCALAPPDATA%/ControlFinanzas (FINANZAS_DATA lo cambia): la sesión de 90 días sobrevive entre aperturas.
- Sin conexión: página local con botón «Reintentar». Los enlaces a otros sitios se abren en el navegador.
"""
import ctypes
import hashlib
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

TITULO = "Control de Finanzas"
URL_POR_DEFECTO = "https://control-finanzas-dc.vercel.app"
MINIMO = (360, 600)
TAMANO_INICIAL = (1280, 860)
VERSION = "0.1.1"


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
    ctypes.windll.kernel32.CreateMutexW(None, False, rf"Local\ControlFinanzas-{huella}")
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

class Api:
    """Lo que la página puede llamar (pywebview.api.*).

    IMPORTANTE: pywebview recorre los atributos públicos de este objeto para exponerlos a JavaScript. Si uno de ellos fuera
    la ventana, recorrería sus objetos nativos de WebView2 (recursión infinita fuera del hilo de la interfaz): la ventana se
    congelaba al cargar cada página. Por eso los datos internos llevan «_» (pywebview los ignora)."""

    def __init__(self, url: str):
        self._url = url
        self._ventana = None

    def reintentar(self):
        if respondio(self._url):
            self._ventana.load_url(self._url)
        else:
            self._ventana.evaluate_js("document.getElementById('m').textContent='Todavía sin conexión.'")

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
    registrar(f"inicio v{VERSION}")
    ventana = webview.create_window(TITULO, url if conectado else None, html=None if conectado else PAGINA_SIN_CONEXION.replace("__URL__", url),
                                    width=ancho, height=alto, min_size=MINIMO, js_api=api)
    api._ventana = ventana

    tamano = {"ancho": ancho, "alto": alto}

    def al_cambiar_tamano(w, h):
        tamano["ancho"], tamano["alto"] = int(w), int(h)

    def al_cargar():
        registrar("página cargada")           # solo se anota: nada de evaluate_js aquí (bloqueaba WebView2)

    def al_cerrar():
        registrar("cerrando")
        try:
            (carpeta_datos() / "ventana.json").write_text(json.dumps(tamano), encoding="utf-8")   # sin leer la ventana
        except OSError:
            pass
        # si algo impide terminar (hilos de WebView2 colgados), a los 5 s se sale a la fuerza
        temporizador = threading.Timer(5.0, lambda: (registrar("cierre forzado a los 5 s"), os._exit(0)))
        temporizador.daemon = True
        temporizador.start()

    ventana.events.loaded += al_cargar
    ventana.events.resized += al_cambiar_tamano
    ventana.events.closing += al_cerrar
    registrar(f"abriendo {url} (conexión: {conectado})")
    inicio = time.time()
    webview.start(storage_path=str(carpeta_datos() / "perfil"), private_mode=False)
    registrar(f"cerrada tras {time.time() - inicio:.0f} s")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001
        registrar(f"error fatal: {error!r}")
        raise
