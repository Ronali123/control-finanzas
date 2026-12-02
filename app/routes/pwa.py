"""App instalable (PWA): manifiesto, service worker y página «sin conexión». Las tres rutas son públicas (sin contraseña)
porque el navegador las pide antes de que exista una sesión; no contienen datos financieros."""
from flask import Blueprint, jsonify, make_response, render_template, url_for

bp = Blueprint("pwa", __name__)

# Versión del caché del service worker: súbela si cambia la página «sin conexión» o la lista de archivos precargados.
VERSION_SW = "v1"

# Único caso con hex fuera de tokens.css: el manifiesto es JSON (no CSS) y no puede usar variables.
# Son los valores CLAROS de --riel (theme_color) y --fondo (background_color) de app/static/css/tokens.css.
THEME_COLOR = "#263445"
BACKGROUND_COLOR = "#f3f5f7"


@bp.app_context_processor
def color_del_tema():
    """Disponible en todas las plantillas como {{ theme_color }} (la barra del navegador/app toma el color del riel)."""
    return {"theme_color": THEME_COLOR}


@bp.route("/manifest.webmanifest")
def manifest():
    datos = {
        "name": "Control de Finanzas", "short_name": "Finanzas", "description": "Control de finanzas personales: cuánto puedes gastar este mes.",
        "start_url": "/", "scope": "/", "display": "standalone", "lang": "es", "orientation": "any",
        "theme_color": THEME_COLOR, "background_color": BACKGROUND_COLOR,
        "icons": [
            {"src": url_for("static", filename="img/icono-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": url_for("static", filename="img/icono-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": url_for("static", filename="img/icono-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    respuesta = make_response(jsonify(datos))
    respuesta.headers["Content-Type"] = "application/manifest+json"
    return respuesta


@bp.route("/sw.js")
def sw():
    """El service worker se sirve desde la raíz para controlar todo el sitio."""
    cuerpo = render_template("pwa/sw.js", version=VERSION_SW, pagina_sin_conexion=url_for("pwa.sin_conexion"))
    respuesta = make_response(cuerpo)
    respuesta.headers["Content-Type"] = "text/javascript; charset=utf-8"
    respuesta.headers["Service-Worker-Allowed"] = "/"
    respuesta.headers["Cache-Control"] = "no-cache"
    return respuesta


@bp.route("/sin-conexion")
def sin_conexion():
    respuesta = make_response(render_template("pwa/sin_conexion.html"))
    respuesta.headers["Cache-Control"] = "no-cache"
    return respuesta
