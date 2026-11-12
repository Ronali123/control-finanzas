"""Tarjetas de crédito: una pestaña por tarjeta con su cupo, lo comprado al contado desde el último cierre y el pago."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..db import db
from ..models import CompraTarjeta, Cuenta, TarjetaCredito
from ..reloj import hoy
from ..services import fechas, tarjetas, validacion as v
from ..services.formato import clp
from ..services.programados import ErrorNegocio
from ..services.saldos import saldos_de_cuentas
from ..services.validacion import ErrorValidacion

bp = Blueprint("tarjetas", __name__, url_prefix="/tarjetas")


def _volver(tarjeta_id: int | None = None):
    return redirect(url_for("tarjetas.index", t=tarjeta_id))


def _cuenta_activa(valor, campo: str) -> Cuenta:
    cuenta = db.session.get(Cuenta, int(valor)) if str(valor or "").isdigit() else None
    if cuenta is None or not cuenta.activa:
        raise ErrorValidacion(f"{campo}: elige una cuenta.")
    return cuenta


@bp.route("/")
def index():
    activas = TarjetaCredito.query.filter_by(activa=True).order_by(TarjetaCredito.nombre).all()
    elegida = next((t for t in activas if str(t.id) == request.args.get("t")), activas[0] if activas else None)
    cuentas = Cuenta.query.filter_by(activa=True).all()
    saldos = saldos_de_cuentas()
    principal = next((c for c in cuentas if c.tipo == "principal"), None)
    return render_template(
        "tarjetas/index.html", tarjetas=activas, elegida=elegida,
        r=tarjetas.resumen_tarjeta(elegida, hoy()) if elegida else None, principal=principal,
        saldo_principal=saldos.get(principal.id, 0) if principal else 0,
        cuentas=sorted(cuentas, key=lambda c: (c.tipo != "principal", c.nombre)))


@bp.route("/<int:tarjeta_id>/cupo", methods=["POST"])
def cupo(tarjeta_id: int):
    tarjeta = db.get_or_404(TarjetaCredito, tarjeta_id)
    try:
        tarjetas.fijar_cupo(tarjeta, v.monto(request.form.get("cupo_total"), "Cupo total", minimo=0),
                            v.monto(request.form.get("cupo_utilizado"), "Cupo utilizado", minimo=0))
        flash("Cupo actualizado.", "ok")
    except (ErrorValidacion, ErrorNegocio) as error:
        flash(str(error), "error")
    return _volver(tarjeta_id)


@bp.route("/<int:tarjeta_id>/pagar", methods=["POST"])
def pagar(tarjeta_id: int):
    tarjeta = db.get_or_404(TarjetaCredito, tarjeta_id)
    f = request.form
    try:
        cuenta = _cuenta_activa(f.get("cuenta_id"), "Pagar desde")
        fecha_pago = v.fecha(f.get("fecha") or hoy().isoformat(), "Fecha de pago")
        if fecha_pago > hoy():
            raise ErrorValidacion("Fecha de pago: no puede ser futura.")
        mes_pago = v.mes(f.get("mes"), fechas.mes_clave(fecha_pago))
        antes = tarjetas.tarjetas_del_mes(mes_pago, hoy())
        tipo_pago = f.get("tipo_pago") or "anticipado"
        mov = tarjetas.registrar_pago(tarjeta, cuenta, v.monto(f.get("monto"), "Monto"), fecha_pago, mes_pago, tipo_pago)
        despues = tarjetas.tarjetas_del_mes(mes_pago, hoy())
        flash(f"Pago de {clp(mov.monto)} registrado desde {cuenta.nombre}.", "ok")
        if tipo_pago == "facturacion":
            flash("Es el monto de tu facturación: sale de tu disponible de este mes y limpia la lista de caducados.", "info")
        else:
            for aviso in tarjetas.explicar_pago(antes, despues):
                flash(aviso, "info")
    except (ErrorValidacion, ErrorNegocio) as error:
        flash(str(error), "error")
    return _volver(tarjeta_id)


@bp.route("/compra/<int:id>/eliminar", methods=["POST"])
def eliminar_compra(id: int):
    compra = db.get_or_404(CompraTarjeta, id)
    tarjeta_id = compra.tarjeta_id
    tarjetas.eliminar_compra(compra)
    flash("Compra eliminada.", "ok")
    return _volver(tarjeta_id)
