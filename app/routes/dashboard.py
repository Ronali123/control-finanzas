"""Dashboard: disponible real, disponible por día y resumen del mes."""
from flask import Blueprint, render_template

from ..models import Credito, Cuenta, TarjetaCredito
from ..reloj import hoy
from ..services import consultas, fechas, presupuesto, programados, tarjetas

bp = Blueprint("dashboard", __name__)


@bp.route("/")
def index():
    fecha_hoy = hoy()
    mes = fechas.mes_clave(fecha_hoy)
    programados.generar_instancias(mes)  # los gastos fijos del mes aparecen como pendientes

    resumen = consultas.resumen_mes(fecha_hoy)
    inicio, fin = fechas.rango_mes(mes)
    cuentas = Cuenta.query.filter_by(activa=True).all()
    por_categoria = consultas.gastos_por_categoria(inicio, fecha_hoy, resumen["tarjetas"].por_categoria)
    resumenes_tarjetas = [tarjetas.resumen_tarjeta(t, fecha_hoy)
                          for t in TarjetaCredito.query.filter_by(activa=True).order_by(TarjetaCredito.nombre).all()]
    cuentas_resumen = consultas.resumen_cuentas(cuentas)
    principal = next((c for c in cuentas if c.tipo == "principal"), None)
    return render_template(
        "dashboard.html", semaforo=presupuesto.semaforo_del_mes(fecha_hoy),
        r=resumen["resultado"], e=resumen["entrada"], mes=mes,
        ingresos_por_recibir=resumen["ingresos_por_recibir"],
        fecha_ingreso_esperado=resumen["fecha_ingreso_esperado"],
        cuentas=cuentas, cuentas_resumen=cuentas_resumen,
        resumenes_tarjetas=resumenes_tarjetas, cuotas_tarjeta=resumen["tarjetas"], principal=principal,
        saldo_principal=cuentas_resumen["saldos"].get(principal.id, 0) if principal else 0,
        deuda_tarjetas=sum(r.cupo["utilizado_estimado"] for r in resumenes_tarjetas),
        deuda_creditos=consultas.deuda_en_creditos(),
        creditos=Credito.query.filter_by(activo=True).count(),
        vencimientos=consultas.proximos_vencimientos(fecha_hoy, resumenes_tarjetas=resumenes_tarjetas),
        ultimos=consultas.ultimos_movimientos(),
        por_categoria=por_categoria,
        total_gastado_categorias=sum(c["total"] for c in por_categoria),
    )
