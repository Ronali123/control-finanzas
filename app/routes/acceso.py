"""Pantalla de ingreso con contraseña única (se exige en la nube o si hay una contraseña configurada)."""
from flask import Blueprint, current_app, redirect, render_template, request, session, url_for

from ..reloj import ahora
from ..services import acceso

bp = Blueprint("acceso", __name__)


@bp.route("/ingresar", methods=["GET", "POST"])
def ingresar():
    hash_contrasena = current_app.config.get("PASSWORD_HASH")
    siguiente = acceso.siguiente_seguro(request.values.get("siguiente"))
    if not current_app.config.get("LOGIN_REQUERIDO") or (hash_contrasena and session.get("ingreso") == acceso.huella(hash_contrasena)):
        return redirect(siguiente)
    if not hash_contrasena:
        return render_template("acceso/ingresar.html", siguiente=siguiente, sin_configurar=True), 503
    error, codigo = None, 200
    if request.method == "POST":
        resultado = acceso.intentar(hash_contrasena, request.form.get("clave", ""), ahora())
        if resultado == "ok":
            session.clear()
            session.permanent = True            # el teléfono la recuerda (PERMANENT_SESSION_LIFETIME)
            session["ingreso"] = acceso.huella(hash_contrasena)
            return redirect(siguiente)
        if resultado == "bloqueado":
            minutos = acceso.minutos_de_bloqueo(ahora())
            error, codigo = f"Demasiados intentos. Espera {minutos} minuto{'' if minutos == 1 else 's'} para volver a intentar.", 429
        else:
            error, codigo = "Contraseña incorrecta.", 401
    return render_template("acceso/ingresar.html", siguiente=siguiente, error=error), codigo


@bp.route("/salir", methods=["POST"])
def salir():
    session.clear()
    return redirect(url_for("acceso.ingresar"))
