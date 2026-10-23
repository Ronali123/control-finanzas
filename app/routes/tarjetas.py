"""Tarjetas de crédito: cuánto pagar antes del cierre, pagos, avances, regularización y proyección de cuotas."""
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
    ancla = f"#tarjeta-{tarjeta_id}" if tarjeta_id else ""
    return redirect(url_for("tarjetas.index") + ancla)


def _cuenta_activa(valor, campo: str) -> Cuenta:
    cuenta = db.session.get(Cuenta, int(valor)) if str(valor or "").isdigit() else None
    if cuenta is None or not cuenta.activa:
        raise ErrorValidacion(f"{campo}: elige una cuenta.")
    return cuenta


@bp.route("/")
def index():
    fecha_hoy = hoy()
    activas = TarjetaCredito.query.filter_by(activa=True).order_by(TarjetaCredito.nombre).all()
    resumenes = [tarjetas.resumen_tarjeta(t, fecha_hoy) for t in activas]
    cuentas = Cuenta.query.filter_by(activa=True).all()
    saldos = saldos_de_cuentas()
    principal = next((c for c in cuentas if c.tipo == "principal"), None)
    try:  # corte que el usuario está revisando para regularizar; si no, el último cierre
        corte_elegido = v.fecha(request.args.get("corte"), "Corte") if request.args.get("corte") else None
    except ErrorValidacion:
        corte_elegido = None
    regularizacion = {}
    for r in resumenes:
        corte = corte_elegido or tarjetas.cierre_anterior(r.tarjeta, fecha_hoy)
        regularizacion[r.tarjeta.id] = {
            "corte": corte, "revisado": corte_elegido is not None,
            "monto": tarjetas.pendiente_a_regularizar(r.tarjeta, corte, fecha_hoy) if corte else 0}
    return render_template(
        "tarjetas/index.html", resumenes=resumenes, principal=principal, regularizacion=regularizacion,
        saldo_principal=saldos.get(principal.id, 0) if principal else 0,
        cuentas=sorted(cuentas, key=lambda c: (c.tipo != "principal", c.nombre)))


# --- pagos, avances y compras -----------------------------------------------------------------

@bp.route("/<int:tarjeta_id>/pagar", methods=["POST"])
def pagar(tarjeta_id: int):
    tarjeta = db.get_or_404(TarjetaCredito, tarjeta_id)
    f = request.form
    try:
        cuenta = _cuenta_activa(f.get("cuenta_id"), "Pagar desde")
        fecha_pago = v.fecha(f.get("fecha") or hoy().isoformat(), "Fecha de pago")
        if fecha_pago > hoy():
            raise ErrorValidacion("Fecha de pago: no puede ser futura.")
        mes_pago = fechas.mes_clave(fecha_pago)
        antes = tarjetas.tarjetas_del_mes(mes_pago, hoy())
        mov = tarjetas.registrar_pago(tarjeta, cuenta, v.monto(f.get("monto"), "Monto"), fecha_pago)
        despues = tarjetas.tarjetas_del_mes(mes_pago, hoy())
        flash(f"Pago de {clp(mov.monto)} registrado desde {cuenta.nombre}. Baja tu cuenta y la deuda de la tarjeta; "
              "no es un gasto nuevo (ya lo descontaste al comprar).", "ok")
        for aviso in tarjetas.explicar_pago(antes, despues):
            flash(aviso, "info")
    except (ErrorValidacion, ErrorNegocio) as error:
        flash(str(error), "error")
    return _volver(tarjeta_id)


@bp.route("/<int:tarjeta_id>/regularizar", methods=["POST"])
def regularizar(tarjeta_id: int):
    """Marca como pagado lo facturado hasta una fecha que ya pagaste antes de usar la app (no toca cuentas)."""
    tarjeta = db.get_or_404(TarjetaCredito, tarjeta_id)
    try:
        corte = v.fecha(request.form.get("corte"), "Fecha de corte")
        if corte >= hoy():
            raise ErrorValidacion("Fecha de corte: debe ser anterior a hoy.")
        if request.form.get("confirmar") != "1":
            monto = tarjetas.pendiente_a_regularizar(tarjeta, corte, hoy())
            flash(f"Hasta el {corte:%d/%m/%Y} figuran {clp(monto)} sin pagar. Revisa que sea lo que ya pagaste y confirma." if monto
                  else f"Hasta el {corte:%d/%m/%Y} no hay nada sin pagar.", "info")
            return redirect(url_for("tarjetas.index", corte=corte.isoformat()) + f"#tarjeta-{tarjeta.id}")
        mov = tarjetas.regularizar_hasta(tarjeta, corte, hoy())
        flash(f"Regularizado: {clp(mov.monto)} marcados como pagados hasta el {corte:%d/%m/%Y}. No cambió ninguna cuenta." if mov
              else "No había nada por regularizar.", "ok")
    except (ErrorValidacion, ErrorNegocio) as error:
        flash(str(error), "error")
    return _volver(tarjeta_id)


@bp.route("/<int:tarjeta_id>/avance", methods=["POST"])
def avance(tarjeta_id: int):
    tarjeta = db.get_or_404(TarjetaCredito, tarjeta_id)
    f = request.form
    try:
        fecha_avance = v.fecha(f.get("fecha") or hoy().isoformat(), "Fecha")
        if fecha_avance > hoy():
            raise ErrorValidacion("Fecha: no puede ser futura.")
        monto = v.monto(f.get("monto"), "Monto")
        cuotas = v.entero(f.get("cuotas") or "1", "Cuotas", 1, tarjetas.MAX_CUOTAS)
        valor = v.monto(f.get("valor_cuota"), "Valor de la cuota") if (f.get("valor_cuota") or "").strip() else monto // cuotas
        tarjetas.registrar_avance(tarjeta, fecha_avance, monto, _cuenta_activa(f.get("cuenta_id"), "Dinero recibido en"), cuotas, valor)
        flash("Avance registrado: el dinero entró a tu cuenta (no es ingreso) y sus cuotas quedan como comprometidas.", "ok")
    except (ErrorValidacion, ErrorNegocio) as error:
        flash(str(error), "error")
    return _volver(tarjeta_id)


@bp.route("/compra/<int:id>/eliminar", methods=["POST"])
def eliminar_compra(id: int):
    compra = db.get_or_404(CompraTarjeta, id)
    tarjeta_id = compra.tarjeta_id
    tarjetas.eliminar_compra(compra)
    flash("Compra eliminada, con todas sus cuotas.", "ok")
    return _volver(tarjeta_id)
