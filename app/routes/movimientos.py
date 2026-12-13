"""Movimientos: listado con filtros, alta/edición/borrado, registro rápido y transferencias."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..db import db
from ..models import AhorroGuardado, Categoria, CompraTarjeta, Cuenta, IngresoProgramado, InstanciaGastoProgramado, Movimiento, TarjetaCredito
from ..reloj import hoy
from ..services import ahorro, consultas, fechas, programados, tarjetas, validacion as v
from ..services.programados import ErrorNegocio
from ..services.validacion import ErrorValidacion

bp = Blueprint("movimientos", __name__, url_prefix="/movimientos")

TIPOS_FORMULARIO = ("gasto", "ingreso", "transferencia")
TIPOS_FILTRO = TIPOS_FORMULARIO + ("pago_tarjeta", "avance", "deposito", "retiro")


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
        "tipo": tipo, "fecha": fecha, "mes": v.mes(form.get("mes"), fechas.mes_clave(fecha)),
        "monto": v.monto(form.get("monto"), "Monto"),
        "categoria_id": None, "cuenta_destino_id": None,
    }
    if tipo == "gasto" and (form.get("medio") or "cuenta") == "tarjeta":
        return {"compra": _leer_compra_con_tarjeta(form, datos, existente)}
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


def _leer_compra_con_tarjeta(form, datos: dict, existente) -> dict:
    """Gasto pagado con tarjeta: contado o en cuotas. Devuelve lo que necesita `tarjetas.registrar_compra`."""
    texto = str(form.get("tarjeta_id") or "")
    tarjeta = db.session.get(TarjetaCredito, int(texto)) if texto.isdigit() else None
    if tarjeta is None or not tarjeta.activa:
        raise ErrorValidacion("Tarjeta: elige una tarjeta.")
    forma = v.una_de(form.get("forma") or "contado", "Forma de pago", ("contado", "cuotas"))
    cuotas, valor_cuota = 1, 0
    if forma == "cuotas":
        cuotas = v.entero(form.get("cuotas"), "Número de cuotas", 2, tarjetas.MAX_CUOTAS)
        if (form.get("valor_cuota") or "").strip():
            valor_cuota = v.monto(form.get("valor_cuota"), "Valor de la cuota")
        else:
            valor_cuota = datos["monto"] // cuotas  # sin dato del banco: cuotas iguales, sin interés
    categoria = _categoria(form.get("categoria_id"), "gasto")
    descripcion = v.opcional(form.get("descripcion"), "Descripción", 200) or categoria.nombre
    return {"tarjeta": tarjeta, "fecha": datos["fecha"], "descripcion": descripcion, "categoria": categoria,
            "monto_total": datos["monto"], "num_cuotas": cuotas, "valor_cuota": valor_cuota, "mes": datos["mes"]}


def _guardar(datos: dict, texto: str) -> None:
    """Guarda lo que devolvió `leer_formulario` (movimiento simple o compra con tarjeta) y avisa al usuario."""
    compra = datos.get("compra")
    if compra is None:
        db.session.add(Movimiento(**datos))
        db.session.commit()
        flash(texto, "ok")
        return
    _avisar_compra(tarjetas.registrar_compra(**compra))


def _avisar_compra(resultado, prefijo: str = "") -> None:
    """Avisos al usuario tras registrar una compra con tarjeta."""
    en_cuotas = resultado.compra.num_cuotas > 1
    mensaje = prefijo + ("Compra en cuotas registrada (solo informativa)." if en_cuotas else "Compra con tarjeta registrada.")
    cargo = resultado.primer_cargo
    if cargo is not None:
        p = cargo.periodo
        mensaje += (f" La 1.ª cuota se factura en el cierre del {p.hasta:%d/%m/%Y}." if en_cuotas
                    else f" Se factura en el cierre del {p.hasta:%d/%m/%Y}: págala antes para no pagar intereses.")
    else:
        mensaje += " Esta tarjeta no tiene día de cierre: agrégalo en Configuración para saber cuándo pagar."
    flash(mensaje, "ok")
    if resultado.excede_cupo:
        flash("Ojo: esta compra supera el cupo disponible estimado de la tarjeta.", "info")


def _valores_formulario(m: Movimiento | None) -> dict:
    if m is None:
        # en una transferencia nueva, el destino sugerido es la primera cuenta que no sea la principal
        otra = Cuenta.query.filter(Cuenta.activa.is_(True), Cuenta.tipo != "principal").order_by(Cuenta.tipo, Cuenta.nombre).first()
        tipo = request.args.get("tipo", "gasto")
        valores = {"tipo": tipo, "fecha": hoy().isoformat(),
                   "mes": fechas.mes_sugerido_ingreso(hoy()) if tipo == "ingreso" else fechas.mes_clave(hoy()),
                   "cuenta_destino_id": otra.id if otra else ""}
        if request.args.get("monto", "").isdigit():  # p. ej. desde Tarjetas: «transferir lo que falta»
            valores["monto"] = int(request.args["monto"])
        return valores
    return {
        "tipo": m.tipo, "fecha": m.fecha.isoformat(), "mes": m.mes_asignado, "monto": m.monto, "descripcion": m.descripcion,
        "categoria_id": m.categoria_id, "cuenta_id": m.cuenta_id, "cuenta_destino_id": m.cuenta_destino_id,
    }


@bp.route("/")
def lista():
    mes = request.args.get("mes") or consultas.mes_activo(hoy())
    try:
        fechas.rango_mes(mes)
    except ValueError:
        mes = fechas.mes_clave(hoy())
    del_mes = Movimiento.query.filter(Movimiento.mes == mes).all()  # todo lo que pertenece al mes, se haya hecho cuando se haya hecho
    filtros = {"categoria": request.args.get("categoria", ""), "cuenta": request.args.get("cuenta", ""),
               "tipo": request.args.get("tipo", "")}
    # filtros de tipo y cuenta: con ellos se calculan también los totales por categoría del costado
    visibles = del_mes
    if filtros["cuenta"].isdigit():
        cid = int(filtros["cuenta"])
        visibles = [m for m in visibles if cid in (m.cuenta_id, m.cuenta_destino_id)]
    if filtros["tipo"] in TIPOS_FILTRO:
        visibles = [m for m in visibles if m.tipo == filtros["tipo"]]
    # categorías del costado: una por categoría general (las subcategorías suman en su general)
    por_general: dict[int, dict] = {}
    for m in visibles:
        if m.categoria is None:
            continue
        general = m.categoria.padre or m.categoria
        fila = por_general.setdefault(general.id, {"categoria": general, "total": 0, "cantidad": 0})
        fila["total"] += m.monto
        fila["cantidad"] += 1
    categorias_lado = sorted(por_general.values(), key=lambda f: (-f["total"], f["categoria"].nombre))
    n_visibles = len(visibles)
    categoria_activa = None  # id de la categoría general resaltada
    tipo_resaltado = filtros["tipo"]  # cifra que se destaca: el tipo filtrado o, si se filtra por categoría, el tipo de esa categoría
    if filtros["categoria"].isdigit():
        elegida = db.session.get(Categoria, int(filtros["categoria"]))
        if elegida is not None:
            categoria_activa = (elegida.padre or elegida).id
            tipo_resaltado = tipo_resaltado or elegida.tipo
            # elegir una categoría general incluye sus subcategorías
            ids = {elegida.id} | {s.id for s in elegida.subcategorias}
            visibles = [m for m in visibles if m.categoria_id in ids]
    movimientos = sorted(visibles, key=lambda m: (m.fecha, m.id), reverse=True)
    # los pagos de gastos programados y el ahorro guardado tienen reglas propias: no se editan desde aquí
    ids = [m.id for m in movimientos]
    con_regla_propia = set()
    if ids:
        con_regla_propia |= {i for (i,) in db.session.query(InstanciaGastoProgramado.movimiento_id)
                             .filter(InstanciaGastoProgramado.movimiento_id.in_(ids))}
        con_regla_propia |= {i for (i,) in db.session.query(AhorroGuardado.movimiento_id)
                             .filter(AhorroGuardado.movimiento_id.in_(ids))}
    return render_template(
        "movimientos/lista.html", movimientos=movimientos, con_regla_propia=con_regla_propia, mes=mes, filtros=filtros,
        mes_ant=fechas.mes_anterior(mes), mes_sig=fechas.mes_despues(mes), n_mes=len(del_mes), n_visibles=n_visibles,
        total_ingresos=sum(m.monto for m in del_mes if m.tipo == "ingreso"),
        total_gastos=sum(m.monto for m in del_mes if m.tipo == "gasto"),
        total_transferencias=sum(m.monto for m in del_mes if m.tipo == "transferencia"),
        categorias_lado=categorias_lado, categoria_activa=categoria_activa, tipo_resaltado=tipo_resaltado,
        categorias=Categoria.query.order_by(Categoria.tipo, Categoria.nombre).all(),
        cuentas=Cuenta.query.order_by(Cuenta.nombre).all(),
    )


@bp.route("/nuevo", methods=["GET", "POST"])
def nuevo():
    if request.method == "POST":
        try:
            _guardar(leer_formulario(request.form), "Movimiento guardado.")
            return redirect(url_for("movimientos.lista"))
        except (ErrorValidacion, ErrorNegocio) as error:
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
    if ahorro.de_movimiento(movimiento.id) is not None:
        flash("Este movimiento es el ahorro guardado del mes. Para cambiarlo, deshazlo en el Dashboard y vuelve a guardarlo.", "error")
        return redirect(url_for("movimientos.lista"))
    if not movimiento.editable:
        flash("Los movimientos de tarjeta no se editan aquí: bórralo y regístralo de nuevo, o corrige el estado de cuenta en Tarjetas.", "error")
        return redirect(url_for("movimientos.lista"))
    if request.method == "POST":
        try:
            datos = leer_formulario(request.form, movimiento)
            if "compra" in datos:
                # el gasto pasa a tarjeta: se borra el original y se crea la compra, todo en una sola transacción
                # (si algo falla, el gasto original queda intacto)
                try:
                    db.session.delete(movimiento)
                    resultado = tarjetas.registrar_compra(**datos["compra"], confirmar=False)
                    db.session.commit()
                except Exception:
                    db.session.rollback()
                    raise
                _avisar_compra(resultado, "El gasto pasó a tarjeta de crédito. ")
                return redirect(url_for("movimientos.lista"))
            for campo, valor in datos.items():
                setattr(movimiento, campo, valor)
            db.session.commit()
            flash("Movimiento actualizado.", "ok")
            return redirect(url_for("movimientos.lista"))
        except (ErrorValidacion, ErrorNegocio) as error:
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
    elif (guardado := ahorro.de_movimiento(movimiento.id)) is not None:
        ahorro.deshacer(guardado)
        flash("Ahorro deshecho: vuelve a quedar como planificado.", "ok")
    elif movimiento.compra_tarjeta_id is not None:
        tarjetas.eliminar_compra(db.session.get(CompraTarjeta, movimiento.compra_tarjeta_id))
        flash("Compra con tarjeta eliminada (con todas sus cuotas).", "ok")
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
        _guardar(leer_formulario(form), "Gasto registrado.")
    except (ErrorValidacion, ErrorNegocio) as error:
        flash(str(error), "error")
    return redirect(request.referrer or url_for("dashboard.index"))


@bp.route("/ingreso-programado/<int:id>/recibir", methods=["POST"])
def recibir_ingreso(id: int):
    """Marca como recibido un ingreso recurrente: crea el movimiento de ingreso real."""
    ip = db.get_or_404(IngresoProgramado, id)
    try:
        cuenta = _cuenta_activa(request.form.get("cuenta_id") or ip.cuenta_id, "Cuenta")
        fecha = v.fecha(request.form.get("fecha") or hoy().isoformat())
        programados.registrar_ingreso_recibido(
            ip, v.monto(request.form.get("monto") or ip.monto, "Monto"), fecha, cuenta.id,
            v.mes(request.form.get("mes"), fechas.mes_clave(fecha)))
        flash(f"Ingreso «{ip.nombre}» registrado como recibido.", "ok")
    except ErrorValidacion as error:
        flash(str(error), "error")
    return redirect(request.referrer or url_for("dashboard.index"))
