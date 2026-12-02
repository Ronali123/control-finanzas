"""Respaldos de la base de datos: crear uno ahora, ver los existentes y descargarlos."""
from pathlib import Path

from flask import Blueprint, current_app, flash, redirect, render_template, send_from_directory, url_for

from ..reloj import ahora
from ..services import respaldos

bp = Blueprint("respaldos", __name__, url_prefix="/respaldos")


def _carpeta() -> Path:
    return Path(current_app.config["RESPALDOS_DIR"])


@bp.route("/")
def index():
    from .configuracion import SECCIONES
    en_nube = not current_app.config.get("DB_ARCHIVO")
    return render_template("respaldos/index.html", respaldos=[] if en_nube else respaldos.listar(_carpeta()),
                           secciones=SECCIONES.values(), carpeta=str(_carpeta()), en_nube=en_nube, pagina_actual="respaldos")


@bp.route("/crear", methods=["POST"])
def crear():
    if not current_app.config.get("DB_ARCHIVO"):
        flash("Con la base en la nube los respaldos los hace Supabase (panel de Supabase → Database → Backups).", "info")
        return redirect(url_for("respaldos.index"))
    try:
        ruta = respaldos.crear(Path(current_app.config["DB_ARCHIVO"]), _carpeta(), ahora())
        flash(f"Respaldo creado: {ruta.name}", "ok")
    except (FileNotFoundError, OSError) as error:
        flash(f"No se pudo respaldar: {error}", "error")
    return redirect(url_for("respaldos.index"))


@bp.route("/descargar/<nombre>")
def descargar(nombre: str):
    ruta = respaldos.ruta_de(_carpeta(), nombre)
    if ruta is None:
        flash("Ese respaldo no existe.", "error")
        return redirect(url_for("respaldos.index"))
    return send_from_directory(_carpeta(), nombre, as_attachment=True)
