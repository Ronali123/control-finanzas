"""Ahorro: guardar el ahorro del mes en una cuenta de ahorro (la caja fuerte) o deshacerlo."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..db import db
from ..models import AhorroGuardado, Cuenta
from ..reloj import hoy
from ..services import ahorro, consultas, fechas, validacion as v
from ..services.saldos import saldos_de_cuentas
from ..services.formato import clp
from ..services.programados import ErrorNegocio
from ..services.validacion import ErrorValidacion

bp = Blueprint("ahorro", __name__, url_prefix="/ahorro")


@bp.route("/")
def index():
    cuentas = Cuenta.query.filter_by(tipo="ahorro", activa=True).order_by(Cuenta.nombre).all()
    elegida = next((c for c in cuentas if str(c.id) == request.args.get("c")), cuentas[0] if cuentas else None)
    saldos = saldos_de_cuentas()
    return render_template(
        "ahorro/index.html", cuentas=cuentas, elegida=elegida, saldos=saldos, total=sum(saldos[c.id] for c in cuentas),
        acciones=ahorro.ACCIONES, historial=ahorro.historial(elegida) if elegida else [], efecto=ahorro.efecto_en_cuenta,
        principal=Cuenta.query.filter_by(tipo="principal", activa=True).first(), mes_por_defecto=consultas.mes_activo(hoy()),
        accion_inicial=request.args.get("accion") if request.args.get("accion") in ahorro.ACCIONES else "enviar")


@bp.route("/cuenta/<int:cuenta_id>/movimiento", methods=["POST"])
def movimiento(cuenta_id: int):
    cuenta = db.get_or_404(Cuenta, cuenta_id)
    f = request.form
    try:
        fecha = v.fecha(f.get("fecha") or hoy().isoformat())
        if fecha > hoy():
            raise ErrorValidacion("Fecha: no puede ser futura.")
        mes = v.mes(f.get("mes"), fechas.mes_clave(fecha))
        principal = Cuenta.query.filter_by(tipo="principal", activa=True).first()
        mov = ahorro.mover(cuenta, f.get("accion"), v.monto(f.get("monto"), "Monto"), fecha, mes,
                           v.opcional(f.get("descripcion"), "Descripción", 200), principal)
        flash(f"{mov.etiqueta_tipo} de {clp(mov.monto)} registrado.", "ok")
        if saldos_de_cuentas()[cuenta.id] < 0:
            flash(f"Ojo: {cuenta.nombre} quedó con saldo negativo. Revisa su saldo.", "info")
    except (ErrorValidacion, ErrorNegocio) as error:
        flash(str(error), "error")
    return redirect(url_for("ahorro.index", c=cuenta.id))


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
