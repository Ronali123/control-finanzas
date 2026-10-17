"""Movimientos: listado con filtros, alta/edición/borrado, registro rápido y transferencias."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..db import db
from ..models import Categoria, Cuenta, IngresoProgramado, Movimiento
from ..reloj import hoy
from ..services import fechas, programados, validacion as v
from ..services.validacion import ErrorValidacion

bp = Blueprint("movimientos", __name__, url_prefix="/movimientos")

TIPOS_FORMULARIO = ("gasto", "ingreso", "transferencia")


def _cuenta_activa(valor, campo: str, actual: int | None = None) -> Cuenta:
    try:
        cuenta = db.session.get(Cuenta, int(valor))
    except (TypeError, ValueError):
        cuenta = None
    if cuenta is None or (not cuenta.activa and cuenta.id != actual):
        raise ErrorValidacion(f"{campo}: elige una cuenta.")
    return cuenta


def _categoria(valor, tipo: str) -> Categoria:
    try:
        cat = db.session.get(Categoria, int(valor))
    except (TypeError, ValueError):
        cat = None
    if cat is None or cat.tipo != tipo:
        raise ErrorValidacion("Categoría: elige una categoría.")
    return cat


def leer_formulario(form, existente: Movimiento | None = None) -> dict:
    """Valida y convierte el formulario de un movimiento. Lanza ErrorValidacion si algo está mal."""
    tipo = v.una_de(form.get("tipo"), "Tipo", TIPOS_FORMULARIO)
    fecha = v.fecha(form.get("fecha"))
    if tipo == "gasto" and fecha > hoy():
        raise ErrorValidacion("Fecha: un gasto no puede ser futuro. Para pagos futuros usa Gastos programados.")
    datos = {
        "tipo": tipo, "fecha": fecha, "monto": v.monto(form.get("monto"), "Monto"),
        "notas": v.opcional(form.get("notas"), "Notas", 500),
        "etiquetas": v.opcional(form.get("etiquetas"), "Etiquetas", 200),
        "categoria_id": None, "cuenta_destino_id": None,
    }
    origen = _cuenta_activa(form.get("cuenta_id"), "Cuenta" if tipo != "transferencia" else "Cuenta de origen",
                            existente.cuenta_id if existente else None)
    datos["cuenta_id"] = origen.id
    descripcion = v.opcional(form.get("descripcion"), "Descripción", 200)
    if tipo == "transferencia":
        destino = _cuenta_activa(form.get("cuenta_destino_id"), "Cuenta de destino",
                                 existente.cuenta_destino_id if existente else None)
        if destino.id == origen.id:
            raise ErrorValidacion("La cuenta de origen y la de destino deben ser distintas.")
        datos["cuenta_destino_id"] = destino.id
        datos["descripcion"] = descripcion or f"Transferencia {origen.nombre} → {destino.nombre}"
    else:
        categoria = _categoria(form.get("categoria_id"), tipo)
        datos["categoria_id"] = categoria.id
        datos["descripcion"] = descripcion or categoria.nombre
    return datos


def _valores_formulario(m: Movimiento | None) -> dict:
    if m is None:
        # en una transferencia nueva, el destino sugerido es la primera cuenta que no sea la principal
        otra = Cuenta.query.filter(Cuenta.activa.is_(True), Cuenta.tipo != "principal").order_by(Cuenta.tipo, Cuenta.nombre).first()
        return {"tipo": request.args.get("tipo", "gasto"), "fecha": hoy().isoformat(),
                "cuenta_destino_id": otra.id if otra else ""}
    return {
        "tipo": m.tipo, "fecha": m.fecha.isoformat(), "monto": m.monto, "descripcion": m.descripcion,
        "categoria_id": m.categoria_id, "cuenta_id": m.cuenta_id, "cuenta_destino_id": m.cuenta_destino_id,
        "notas": m.notas or "", "etiquetas": m.etiquetas or "",
    }


@bp.route("/")
def lista():
    mes = request.args.get("mes") or fechas.mes_clave(hoy())
    try:
        inicio, fin = fechas.rango_mes(mes)
    except ValueError:
        mes = fechas.mes_clave(hoy())
        inicio, fin = fechas.rango_mes(mes)
    consulta = Movimiento.query.filter(Movimiento.fecha >= inicio, Movimiento.fecha <= fin)
    filtros = {"categoria": request.args.get("categoria", ""), "cuenta": request.args.get("cuenta", ""),
               "tipo": request.args.get("tipo", "")}
    if filtros["categoria"].isdigit():
        consulta = consulta.filter(Movimiento.categoria_id == int(filtros["categoria"]))
    if filtros["cuenta"].isdigit():
        cid = int(filtros["cuenta"])
        consulta = consulta.filter((Movimiento.cuenta_id == cid) | (Movimiento.cuenta_destino_id == cid))
    if filtros["tipo"] in TIPOS_FORMULARIO:
        consulta = consulta.filter(Movimiento.tipo == filtros["tipo"])
    movimientos = consulta.order_by(Movimiento.fecha.desc(), Movimiento.id.desc()).all()
    return render_template(
        "movimientos/lista.html", movimientos=movimientos, mes=mes, filtros=filtros,
        total_ingresos=sum(m.monto for m in movimientos if m.tipo == "ingreso"),
        total_gastos=sum(m.monto for m in movimientos if m.tipo == "gasto"),
        categorias=Categoria.query.order_by(Categoria.tipo, Categoria.nombre).all(),
        cuentas=Cuenta.query.order_by(Cuenta.nombre).all(),
    )


@bp.route("/nuevo", methods=["GET", "POST"])
def nuevo():
    if request.method == "POST":
        try:
            db.session.add(Movimiento(**leer_formulario(request.form)))
            db.session.commit()
            flash("Movimiento guardado.", "ok")
            return redirect(url_for("movimientos.lista"))
        except ErrorValidacion as error:
            flash(str(error), "error")
        valores = request.form
    else:
        valores = _valores_formulario(None)
    return render_template("movimientos/form.html", valores=valores, titulo="Nuevo movimiento", movimiento=None,
                           categorias=Categoria.query.filter_by(activa=True).order_by(Categoria.nombre).all())


@bp.route("/<int:id>/editar", methods=["GET", "POST"])
def editar(id: int):
    movimiento = db.get_or_404(Movimiento, id)
    if programados.instancia_de_movimiento(movimiento.id) is not None:
        flash("Este movimiento viene de un gasto programado. Para cambiarlo, deshaz el pago en Gastos programados y vuelve a pagarlo.", "error")
        return redirect(url_for("movimientos.lista"))
    if request.method == "POST":
        try:
            for campo, valor in leer_formulario(request.form, movimiento).items():
                setattr(movimiento, campo, valor)
            db.session.commit()
            flash("Movimiento actualizado.", "ok")
            return redirect(url_for("movimientos.lista"))
        except ErrorValidacion as error:
            flash(str(error), "error")
        valores = request.form
    else:
        valores = _valores_formulario(movimiento)
    return render_template("movimientos/form.html", valores=valores, titulo="Editar movimiento", movimiento=movimiento,
                           categorias=Categoria.query.order_by(Categoria.nombre).all())


@bp.route("/<int:id>/eliminar", methods=["POST"])
def eliminar(id: int):
    movimiento = db.get_or_404(Movimiento, id)
    instancia = programados.instancia_de_movimiento(movimiento.id)
    if instancia is not None:
        programados.deshacer_pago(instancia)  # el gasto programado vuelve a quedar pendiente
        flash("Pago deshecho: el gasto programado quedó pendiente otra vez.", "ok")
    else:
        db.session.delete(movimiento)
        db.session.commit()
        flash("Movimiento eliminado.", "ok")
    return redirect(request.referrer or url_for("movimientos.lista"))


@bp.route("/rapido", methods=["POST"])
def rapido():
    """Registro rápido de gasto (botón flotante): monto, categoría y cuenta; fecha de hoy por defecto."""
    form = request.form.to_dict()
    form["tipo"] = "gasto"
    form["fecha"] = form.get("fecha") or hoy().isoformat()
    try:
        db.session.add(Movimiento(**leer_formulario(form)))
        db.session.commit()
        flash("Gasto registrado.", "ok")
    except ErrorValidacion as error:
        flash(str(error), "error")
    return redirect(request.referrer or url_for("dashboard.index"))


@bp.route("/ingreso-programado/<int:id>/recibir", methods=["POST"])
def recibir_ingreso(id: int):
    """Marca como recibido un ingreso recurrente: crea el movimiento de ingreso real."""
    ip = db.get_or_404(IngresoProgramado, id)
    try:
        cuenta = _cuenta_activa(request.form.get("cuenta_id") or ip.cuenta_id, "Cuenta")
        programados.registrar_ingreso_recibido(
            ip, v.monto(request.form.get("monto") or ip.monto, "Monto"),
            v.fecha(request.form.get("fecha") or hoy().isoformat()), cuenta.id)
        flash(f"Ingreso «{ip.nombre}» registrado como recibido.", "ok")
    except ErrorValidacion as error:
        flash(str(error), "error")
    return redirect(request.referrer or url_for("dashboard.index"))
