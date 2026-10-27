"""Ahorro: guardar el ahorro del mes en una cuenta de ahorro (la caja fuerte) o deshacerlo."""
from flask import Blueprint, flash, redirect, request, url_for

from ..db import db
from ..models import AhorroGuardado, Cuenta
from ..reloj import hoy
from ..services import ahorro, fechas, validacion as v
from ..services.formato import clp
from ..services.programados import ErrorNegocio
from ..services.validacion import ErrorValidacion

bp = Blueprint("ahorro", __name__, url_prefix="/ahorro")


@bp.route("/guardar", methods=["POST"])
def guardar():
    f = request.form
    mes = fechas.mes_clave(hoy())
    try:
        fecha = v.fecha(f.get("fecha") or hoy().isoformat())
        if fecha > hoy():
            raise ErrorValidacion("Fecha: no puede ser futura.")
        mes = v.mes(f.get("mes"), fechas.mes_clave(fecha))
        destino = db.session.get(Cuenta, int(f["cuenta_destino_id"])) if (f.get("cuenta_destino_id") or "").isdigit() else None
        if destino is None or not destino.activa or destino.tipo != "ahorro":
            raise ErrorValidacion("Cuenta de ahorro: elige a dónde enviarlo.")
        origen = Cuenta.query.filter_by(tipo="principal", activa=True).first()
        if origen is None:
            raise ErrorValidacion("No hay una cuenta principal desde la cual enviar el ahorro.")
        monto = v.monto(f.get("monto"), "Monto")
        ahorro.guardar(mes, monto, fecha, origen, destino)
        flash(f"🔒 Ahorro de {clp(monto)} guardado en {destino.nombre}.", "ok")
    except (ErrorValidacion, ErrorNegocio) as error:
        flash(str(error), "error")
    return redirect(url_for("dashboard.index", mes=mes))


@bp.route("/<mes>/omitir", methods=["POST"])
def omitir(mes: str):
    try:
        fechas.rango_mes(mes)
        ahorro.omitir(mes)
        flash("Este mes no se ahorra: el monto planificado vuelve a tu disponible.", "ok")
    except (ValueError, ErrorNegocio) as error:
        flash(str(error) if isinstance(error, ErrorNegocio) else "Mes inválido.", "error")
    return redirect(url_for("dashboard.index", mes=mes))


@bp.route("/<mes>/deshacer", methods=["POST"])
def deshacer(mes: str):
    guardado = AhorroGuardado.query.filter_by(mes=mes).first_or_404()
    ahorro.deshacer(guardado)
    flash("Listo: el ahorro vuelve a quedar como planificado.", "ok")
    return redirect(url_for("dashboard.index", mes=mes))
