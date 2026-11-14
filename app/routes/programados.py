"""Gastos programados: plantillas (fijos), instancias mensuales y pago."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..db import db
from ..models import (
    Categoria, Cuenta, GastoProgramado, InstanciaGastoProgramado, TarjetaCredito, TIPOS_GASTO_PROGRAMADO,
)
from ..reloj import hoy
from ..services import ajustes, consultas, fechas, programados, validacion as v
from ..services.validacion import ErrorValidacion

bp = Blueprint("programados", __name__, url_prefix="/programados")


def _medio(form) -> tuple[int | None, int | None]:
    """(cuenta_id, tarjeta_id) del medio de pago elegido. El campo `medio` vale «c:ID» (cuenta) o «t:ID» (tarjeta);
    se acepta también `cuenta_id` suelto. Sin elección devuelve (None, None)."""
    texto = (form.get("medio") or "").strip()
    if not texto and form.get("cuenta_id"):
        texto = f"c:{form['cuenta_id']}"
    if not texto:
        return None, None
    clase, _, ident = texto.partition(":")
    if clase not in ("c", "t") or not ident.isdigit():
        raise ErrorValidacion("Medio de pago: elección inválida.")
    if clase == "c":
        cuenta = db.session.get(Cuenta, int(ident))
        if cuenta is None or not cuenta.activa:
            raise ErrorValidacion("Medio de pago: cuenta inválida.")
        return cuenta.id, None
    tarjeta = db.session.get(TarjetaCredito, int(ident))
    if tarjeta is None or not tarjeta.activa:
        raise ErrorValidacion("Medio de pago: tarjeta inválida.")
    return None, tarjeta.id


def _leer(form, existente: GastoProgramado | None = None) -> dict:
    cuenta_id, tarjeta_id = _medio(form)
    categoria = db.session.get(Categoria, int(form["categoria_id"])) if (form.get("categoria_id") or "").isdigit() else None
    if categoria is None or categoria.tipo != "gasto":
        raise ErrorValidacion("Categoría: elige una categoría de gasto.")
    tipo = v.una_de(form.get("tipo") or (existente.tipo if existente else "fijo"), "Tipo", TIPOS_GASTO_PROGRAMADO)
    return {
        "nombre": v.requerido(form.get("nombre"), "Nombre", 80),
        "categoria_id": categoria.id,
        "monto": v.monto(form.get("monto"), "Monto mensual" if tipo == "fijo" else "Monto estimado inicial"),
        "dia_vencimiento": v.dia_del_mes(form.get("dia_vencimiento"), "Día de vencimiento"),
        "cuenta_id": cuenta_id,
        "tarjeta_id": tarjeta_id,
        "tipo": tipo,
    }


@bp.route("/")
def lista():
    activo = consultas.mes_activo(hoy())
    mes = request.args.get("mes") or activo
    try:
        fechas.rango_mes(mes)
    except ValueError:
        mes = activo
    if programados.mes_generable(mes, hoy(), activo):
        programados.generar_instancias(mes)
    instancias = (InstanciaGastoProgramado.query.filter_by(mes=mes).all())
    instancias.sort(key=lambda i: (i.estado == "pagado", i.fecha_vencimiento))
    pendiente = sum(i.monto_estimado for i in instancias if i.estado == "pendiente")
    pagado = sum(i.monto_real for i in instancias if i.estado == "pagado")
    return render_template(
        "programados/lista.html", mes=mes, mes_ant=fechas.mes_anterior(mes), mes_sig=fechas.mes_despues(mes), instancias=instancias, total_pendiente=pendiente, total_pagado=pagado,
        gastos=GastoProgramado.query.order_by(GastoProgramado.activo.desc(), GastoProgramado.dia_vencimiento, GastoProgramado.id).all(),
        categorias=Categoria.query.filter_by(tipo="gasto", activa=True).order_by(Categoria.nombre).all(),
        sin_valor_uf=ajustes.valor_uf() == 0,
    )


@bp.route("/nuevo", methods=["GET", "POST"])
def nuevo():
    if request.method == "POST":
        try:
            db.session.add(GastoProgramado(**_leer(request.form)))
            db.session.commit()
            programados.generar_instancias(consultas.mes_activo(hoy()))
            flash("Gasto creado. Ya aparece como pendiente este mes.", "ok")
            return redirect(url_for("programados.lista"))
        except ErrorValidacion as error:
            flash(str(error), "error")
    return render_template(
        "programados/form.html", gasto=None, valores=request.form if request.method == "POST" else None,
        categorias=Categoria.query.filter_by(tipo="gasto", activa=True).order_by(Categoria.nombre).all())


@bp.route("/<int:id>/editar", methods=["GET", "POST"])
def editar(id: int):
    gasto = db.get_or_404(GastoProgramado, id)
    if gasto.credito is not None:
        flash("Esta cuota pertenece a un crédito: edítala en Configuración → Créditos.", "error")
        return redirect(url_for("programados.lista"))
    if request.method == "POST":
        try:
            for campo, valor in _leer(request.form, gasto).items():
                setattr(gasto, campo, valor)
            db.session.commit()
            # las instancias pendientes toman el nuevo monto (o promedio); las pagadas quedan como están
            programados.generar_instancias(fechas.mes_clave(hoy()))
            flash("Gasto actualizado.", "ok")
            return redirect(url_for("programados.lista"))
        except ErrorValidacion as error:
            flash(str(error), "error")
    return render_template(
        "programados/form.html", gasto=gasto, valores=request.form if request.method == "POST" else None,
        categorias=Categoria.query.filter_by(tipo="gasto", activa=True).order_by(Categoria.nombre).all())


@bp.route("/<int:id>/historial")
def historial(id: int):
    """Lo pagado mes a mes por un servicio, contra lo que se había estimado."""
    gasto = db.get_or_404(GastoProgramado, id)
    pagadas = programados.historial_variable(gasto)
    ventana = ajustes.ventana_promedio()
    return render_template(
        "programados/historial.html", gasto=gasto, pagadas=pagadas, ventana=ventana,
        estimado_proximo=programados.estimar_variable(gasto, fechas.mes_clave(hoy())),
        promedio_total=(sum(i.monto_real for i in pagadas) // len(pagadas)) if pagadas else None,
        maximo=max((i.monto_real for i in pagadas), default=0))


@bp.route("/<int:id>/eliminar", methods=["POST"])
def eliminar(id: int):
    gasto = db.get_or_404(GastoProgramado, id)
    if gasto.credito is not None:
        flash("Esta cuota pertenece a un crédito: gestiónala en Configuración → Créditos.", "error")
        return redirect(url_for("programados.lista"))
    for inst in list(gasto.instancias):
        if inst.estado == "pendiente":
            db.session.delete(inst)
    pagadas = [i for i in gasto.instancias if i.estado == "pagado"]
    if pagadas:
        gasto.activo = False  # hay historial de pagos: se desactiva en vez de borrar
        flash("Gasto fijo desactivado (conserva su historial de pagos).", "ok")
    else:
        db.session.delete(gasto)
        flash("Gasto fijo eliminado.", "ok")
    db.session.commit()
    return redirect(url_for("programados.lista"))


@bp.route("/<int:id>/reactivar", methods=["POST"])
def reactivar(id: int):
    gasto = db.get_or_404(GastoProgramado, id)
    if gasto.credito is None:
        gasto.activo = True
        db.session.commit()
        programados.generar_instancias(fechas.mes_clave(hoy()))
        flash("Gasto fijo reactivado.", "ok")
    return redirect(url_for("programados.lista"))


@bp.route("/instancia/<int:id>/pagar", methods=["POST"])
def pagar(id: int):
    inst = db.get_or_404(InstanciaGastoProgramado, id)
    try:
        cuenta_id, tarjeta_id = _medio(request.form)
        if cuenta_id is None and tarjeta_id is None:
            raise ErrorValidacion("Pagar con: elige una cuenta o una tarjeta.")
        fecha_pago = v.fecha(request.form.get("fecha") or hoy().isoformat(), "Fecha de pago")
        if fecha_pago > hoy():
            raise ErrorValidacion("Fecha de pago: no puede ser futura.")
        programados.pagar_instancia(inst, v.monto(request.form.get("monto_real"), "Monto real"), fecha_pago, cuenta_id, tarjeta_id)
        if tarjeta_id is not None:
            flash(f"«{inst.gasto_programado.nombre}» cargado a la tarjeta: queda por pagar antes del cierre.", "ok")
        else:
            flash(f"«{inst.gasto_programado.nombre}» pagado.", "ok")
    except (ErrorValidacion, programados.ErrorNegocio) as error:
        flash(str(error), "error")
    return redirect(request.referrer or url_for("programados.lista"))


@bp.route("/instancia/<int:id>/deshacer", methods=["POST"])
def deshacer(id: int):
    programados.deshacer_pago(db.get_or_404(InstanciaGastoProgramado, id))
    flash("Pago deshecho: vuelve a quedar pendiente.", "ok")
    return redirect(request.referrer or url_for("programados.lista"))
