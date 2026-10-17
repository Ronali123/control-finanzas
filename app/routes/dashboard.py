"""Dashboard: disponible real, disponible por día y resumen del mes."""
from flask import Blueprint, render_template

from ..models import Cuenta, Credito
from ..reloj import hoy
from ..services import consultas, fechas, programados

bp = Blueprint("dashboard", __name__)


@bp.route("/")
def index():
    fecha_hoy = hoy()
    mes = fechas.mes_clave(fecha_hoy)
    programados.generar_instancias(mes)  # los gastos fijos del mes aparecen como pendientes

    resumen = consultas.resumen_mes(fecha_hoy)
    inicio, fin = fechas.rango_mes(mes)
    cuentas = Cuenta.query.filter_by(activa=True).all()
    por_categoria = consultas.gastos_por_categoria(inicio, fecha_hoy)
    return render_template(
        "dashboard.html",
        r=resumen["resultado"], e=resumen["entrada"], mes=mes,
        ingresos_por_recibir=resumen["ingresos_por_recibir"],
        fecha_ingreso_esperado=resumen["fecha_ingreso_esperado"],
        cuentas=cuentas, cuentas_resumen=consultas.resumen_cuentas(cuentas),
        deuda_creditos=consultas.deuda_en_creditos(),
        creditos=Credito.query.filter_by(activo=True).count(),
        vencimientos=consultas.proximos_vencimientos(fecha_hoy),
        ultimos=consultas.ultimos_movimientos(),
        por_categoria=por_categoria,
        total_gastado_categorias=sum(c["total"] for c in por_categoria),
    )
