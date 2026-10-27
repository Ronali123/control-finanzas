"""Presupuesto mensual por categoría: definir montos, ver barras de avance y copiar el mes anterior."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..db import db
from ..models import Categoria
from ..reloj import hoy
from ..services import consultas, fechas, presupuesto, validacion as v
from ..services.validacion import ErrorValidacion

bp = Blueprint("presupuesto", __name__, url_prefix="/presupuesto")


def _mes_pedido(valor: str | None) -> str:
    try:
        fechas.rango_mes(valor or "")
        return valor
    except ValueError:
        return fechas.mes_clave(hoy())


@bp.route("/")
def index():
    mes = _mes_pedido(request.args.get("mes"))
    filas = presupuesto.filas_del_mes(mes, hoy())
    con_presupuesto = [f for f in filas if f.presupuesto]
    return render_template(
        "presupuesto/index.html", mes=mes, filas=filas, mes_ant=fechas.mes_anterior(mes), mes_sig=fechas.mes_despues(mes),
        total_presupuesto=sum(f.presupuesto for f in filas),
        total_gastado_con_presupuesto=sum(f.gastado for f in con_presupuesto),
        total_gastado=sum(f.gastado for f in filas),
        hay_anterior=bool(presupuesto.presupuestos_del_mes(fechas.mes_anterior(mes))),
        semaforo=presupuesto.semaforo_del_mes(hoy(), mes) if mes == consultas.mes_activo(hoy()) else None,
    )


@bp.route("/guardar", methods=["POST"])
def guardar():
    mes = _mes_pedido(request.form.get("mes"))
    try:
        nuevos = {}
        for categoria in Categoria.query.filter_by(tipo="gasto").all():
            texto = (request.form.get(f"monto_{categoria.id}") or "").strip()
            if f"monto_{categoria.id}" in request.form:
                nuevos[categoria.id] = v.monto(texto, f"Presupuesto de «{categoria.nombre}»", minimo=0) if texto else 0
        for categoria_id, monto in nuevos.items():
            presupuesto.fijar(mes, categoria_id, monto)
        db.session.commit()
        flash("Presupuesto guardado.", "ok")
    except ErrorValidacion as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("presupuesto.index", mes=mes))


@bp.route("/copiar", methods=["POST"])
def copiar():
    mes = _mes_pedido(request.form.get("mes"))
    copiadas = presupuesto.copiar_mes_anterior(mes)
    if copiadas:
        flash(f"Se copiaron {copiadas} categoría{'s' if copiadas != 1 else ''} del mes anterior.", "ok")
    else:
        flash("No había nada que copiar: el mes anterior no tiene presupuesto o ya tienes todos esos montos.", "error")
    return redirect(url_for("presupuesto.index", mes=mes))


@bp.route("/sugeridos", methods=["POST"])
def sugeridos():
    """Rellena con el «presupuesto sugerido» de cada categoría las que aún no tienen monto este mes."""
    mes = _mes_pedido(request.form.get("mes"))
    actuales = presupuesto.presupuestos_del_mes(mes)
    puestas = 0
    for categoria in Categoria.query.filter_by(tipo="gasto", activa=True).all():
        if categoria.presupuesto_sugerido and categoria.id not in actuales:
            presupuesto.fijar(mes, categoria.id, categoria.presupuesto_sugerido)
            puestas += 1
    db.session.commit()
    flash(f"Se usó el presupuesto sugerido en {puestas} categoría{'s' if puestas != 1 else ''}." if puestas
          else "Ninguna categoría sin monto tiene presupuesto sugerido (se define en Configuración → Categorías).",
          "ok" if puestas else "error")
    return redirect(url_for("presupuesto.index", mes=mes))
