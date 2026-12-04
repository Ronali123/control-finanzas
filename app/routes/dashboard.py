"""Dashboard: disponible real, disponible por día y resumen del mes."""
from flask import Blueprint, render_template, request

from ..models import Credito, Cuenta, TarjetaCredito
from ..reloj import hoy
from ..services import ahorro, ajustes, consultas, fechas, presupuesto, programados, resumen_dashboard, tarjetas

bp = Blueprint("dashboard", __name__)


@bp.route("/")
def index():
    fecha_hoy = hoy()
    activo = consultas.mes_activo(fecha_hoy)
    mes = request.args.get("mes") or activo
    try:
        fechas.rango_mes(mes)
    except ValueError:
        mes = activo
    if programados.mes_generable(mes, fecha_hoy, activo):
        programados.generar_instancias(mes)  # los gastos fijos del mes aparecen como pendientes

    resumen = consultas.resumen_mes(fecha_hoy, mes)
    principales = presupuesto.por_categoria_principal(mes, fecha_hoy)
    extras = consultas.ingresos_extra(mes, fecha_hoy)
    cuentas = Cuenta.query.filter_by(activa=True).all()
    por_categoria = consultas.gastos_del_mes(mes, fecha_hoy)
    resumenes_tarjetas = [tarjetas.resumen_tarjeta(t, fecha_hoy)
                          for t in TarjetaCredito.query.filter_by(activa=True).order_by(TarjetaCredito.id).all()]
    cuentas_resumen = consultas.resumen_cuentas(cuentas)
    principal = next((c for c in cuentas if c.tipo == "principal"), None)
    semaforo = presupuesto.semaforo_del_mes(fecha_hoy, mes)
    vencimientos = consultas.proximos_vencimientos(fecha_hoy, resumenes_tarjetas=resumenes_tarjetas, mes_activo=activo)
    acumulado = resumen_dashboard.gasto_acumulado(mes, fecha_hoy, semaforo.presupuesto if semaforo else 0)
    alertas = resumen_dashboard.alertas(
        [{"nombre": p.categoria.nombre, "presupuesto": p.presupuesto, "pct": p.pct} for p in principales],
        resumen["resultado"].disponible_real, semaforo.color if semaforo else None,
        resumen_dashboard.boletas_pagadas(mes), sum(1 for v in vencimientos if v["vencido"]))
    return render_template(
        "dashboard.html", partidas=consultas.partidas_de_cifras(fecha_hoy, mes), semaforo=semaforo, acumulado=acumulado, alertas=alertas,
        top_gastos=resumen_dashboard.top_gastos(mes, fecha_hoy),
        r=resumen["resultado"], e=resumen["entrada"], mes=mes, mes_activo=activo,
        mes_anterior=fechas.mes_anterior(mes), mes_siguiente=fechas.mes_despues(mes),
        mes_ingreso_sugerido=fechas.mes_sugerido_ingreso(fecha_hoy),
        ahorro_guardado=ahorro.del_mes(mes), ahorro_mensual=ajustes.ahorro_mensual(),
        cuentas_ahorro=sorted((c for c in cuentas if c.tipo == "ahorro"), key=lambda c: c.nombre),
        ingresos_por_recibir=resumen["ingresos_por_recibir"],
        fecha_ingreso_esperado=resumen["fecha_ingreso_esperado"],
        cuentas=cuentas, cuentas_resumen=cuentas_resumen,
        resumenes_tarjetas=resumenes_tarjetas, cuotas_tarjeta=resumen["tarjetas"], principal=principal,
        saldo_principal=cuentas_resumen["saldos"].get(principal.id, 0) if principal else 0,
        deuda_tarjetas=sum(r.cupo["utilizado_estimado"] for r in resumenes_tarjetas),
        deuda_creditos=consultas.deuda_en_creditos(),
        creditos=Credito.query.filter_by(activo=True).count(),
        vencimientos=vencimientos,
        ultimos=consultas.ultimos_movimientos(),
        por_categoria=por_categoria, ingresos_extra=extras, total_extra=sum(m.monto for m in extras), principales=principales, principales_json=[
            {"nombre": p.categoria.nombre, "icono": p.categoria.icono, "gastado": p.gastado, "presupuesto": p.presupuesto,
             "subs": [{"nombre": s.categoria.nombre, "gastado": s.gastado} for s in p.subcategorias if s.gastado]}
            for p in principales],
        total_gastado_categorias=sum(c["total"] for c in por_categoria),
    )


@bp.route("/reportes")
def reportes():
    """Reportes (Fase 4): por ahora solo existe el acceso en el menú, sin cálculos."""
    return render_template("reportes.html")
